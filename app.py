import sqlite3 
import time 
import random
from urllib.parse import urlparse 
from apscheduler.schedulers.background import BackgroundScheduler
import os 
from dotenv import load_dotenv 
from groq import APIError, Groq
load_dotenv()

api_key=os.getenv("GROQ_API_KEY") 
client=Groq(api_key=api_key) if api_key else None


import requests 
from flask import Flask, request, jsonify ,render_template

app=Flask(__name__) 
DATABASE = 'websites.db' 


class AIConfigurationError(RuntimeError):
    pass


class AIProviderError(RuntimeError):
    pass

# Connectiing database
def get_db():
    conn=sqlite3.connect(DATABASE) 
    conn.row_factory=sqlite3.Row 
    return conn 

#create database tables 

def init_db():
    conn=get_db() 

    conn.execute("""CREATE TABLE IF NOT EXISTS websites (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY AUTOINCREMENT,website_id INTEGER NOT NULL,status TEXT NOT NULL,response_time REAL,http_status INTEGER,error TEXT,checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(website_id) REFERENCES websites(id))""") 

    conn.commit() 
    conn.close() 

#validate website url 

def validate_url(url):
    try:
        parsed=urlparse(url) 
        return (
            parsed.scheme in ("http","https") 
            and bool(parsed.netloc)
            and not any(c.isspace() for c in url)
        )
    except ValueError:
        return False 

# check the website working or not ..
def check_website(url):
    start_time=time.perf_counter() 

    try:
        response=requests.get(
            url,
            timeout=8,
            allow_redirects=True
        )
        elapsed=(time.perf_counter()-start_time)*1000 

        if response.status_code>=500:
            status="DOWN" 
        elif elapsed>=2000:
            status="SLOW" 
        else:
            status="UP" 

        return {
            "status": status,
            "response_time": round(elapsed,2),
            "http_status": response.status_code,
            "error":None
        } 
    except requests.exceptions.SSLError:
        return {
            "status": "DOWN",
            "response_time": None,
            "http_status": None,
            "error": "SSL certificate error"
        }

    except requests.exceptions.Timeout:
        return {
            "status": "DOWN",
            "response_time": None,
            "http_status": None,
            "error": "Request timed out"
        } 
    except requests.exceptions.RequestException as error:
        return {
            "status": "DOWN",
            "response_time": None,
            "http_status": None,
            "error": str(error)
        } 


#Automtically check all of the registered websites 

def check_all_websites():
    conn=get_db() 
    sites=conn.execute("SELECT id,url FROM websites").fetchall()
    conn.close()

    for site in sites:
        result=check_website(site["url"])
        conn=get_db() 
        conn.execute("""INSERT INTO checks(website_id,status,response_time,http_status,error) VALUES(?,?,?,?,?)""",(
            site["id"],
            result["status"],
            result["response_time"],
            result["http_status"],
            result["error"]
        ))

        conn.commit()
        conn.close()

        print(
            f"{site["url"]}:{result["status"]}"
            f"({result["response_time"]} ms)"
        )

#Add a website
@app.route("/api/sites", methods=["POST"])

def add_website():
    data=request.get_json(silent=True) or {} 
    url=data.get("url","").strip() 

    if not validate_url(url):
        return jsonify({"error":"Invalid URL.Please enter a valid HTTP or HTTPS URL"}), 400
    conn=get_db() 

    try:
        cursor = conn.execute(
            "INSERT INTO websites (url) VALUES (?)",
            (url,)
        )
        conn.commit()
        website_id = cursor.lastrowid

        return jsonify({
            "message": "Website added successfully",
            "id": website_id,
            "url": url
        }), 201

    except sqlite3.IntegrityError:
        return jsonify({"error": "Website already exists"}), 409

    finally:
        conn.close()


# 6. Get all websites and uptime
@app.route("/api/sites", methods=["GET"])
def get_websites():
    conn = get_db()

    websites = conn.execute("""
        SELECT
            w.id,
            w.url,
            (
                SELECT c.status
                FROM checks c
                WHERE c.website_id = w.id
                ORDER BY c.id DESC
                LIMIT 1
            ) AS status,
            (
                SELECT ROUND(c.response_time, 2)
                FROM checks c
                WHERE c.website_id = w.id
                ORDER BY c.id DESC
                LIMIT 1
            ) AS response_time,
            (
                SELECT ROUND(
                    100.0 * SUM(
                        CASE WHEN c.status IN ('UP', 'SLOW')
                        THEN 1 ELSE 0 END
                    ) / COUNT(*), 2
                )
                FROM checks c
                WHERE c.website_id = w.id
            ) AS uptime
        FROM websites w
        ORDER BY w.id DESC
    """).fetchall()

    conn.close()

    result = []
    for site in websites:
        item = dict(site)
        item["status"] = item["status"] or "PENDING"
        item["uptime"] = item["uptime"] if item["uptime"] is not None else 0
        result.append(item)

    return jsonify(result)


# 7. Remove a website
@app.route("/api/sites/<int:site_id>", methods=["DELETE"])
def delete_website(site_id):
    conn = get_db()

    conn.execute(
        "DELETE FROM checks WHERE website_id = ?",
        (site_id,)
    )

    cursor = conn.execute(
        "DELETE FROM websites WHERE id = ?",
        (site_id,)
    )

    conn.commit()
    deleted = cursor.rowcount
    conn.close()

    if deleted == 0:
        return jsonify({"error": "Website not found"}), 404

    return jsonify({"message": "Website removed successfully"})


# 8. Manually check a website
@app.route("/api/sites/<int:site_id>/check", methods=["POST"])
def run_check(site_id):
    conn = get_db()

    site = conn.execute(
        "SELECT * FROM websites WHERE id = ?",
        (site_id,)
    ).fetchone()

    if site is None:
        conn.close()
        return jsonify({"error": "Website not found"}), 404

    result = check_website(site["url"])

    conn.execute("""
        INSERT INTO checks
        (website_id, status, response_time, http_status, error)
        VALUES (?, ?, ?, ?, ?)
    """, (
        site_id,
        result["status"],
        result["response_time"],
        result["http_status"],
        result["error"]
    ))

    conn.commit()
    conn.close()

    return jsonify(result)


# 9. Get response-time history for charts
@app.route("/api/sites/<int:site_id>/history", methods=["GET"])
def get_history(site_id):
    conn = get_db()

    history = conn.execute("""
        SELECT response_time, status, checked_at
        FROM checks
        WHERE website_id = ?
        ORDER BY id DESC
        LIMIT 50
    """, (site_id,)).fetchall()

    conn.close()

    return jsonify([dict(row) for row in reversed(history)])

#Home page-Display dashboard 

@app.route("/")
def home():
    return render_template("index.html")
# 10. Start the application

#Add ai function 

def explain_failure_website(url,status,error,http_status):
    if client is None:
        raise AIConfigurationError(
            "GROQ_API_KEY is missing. Add it to .env and restart the app."
        )
    prompt = f"""You are a website monitoring assistant helping someone who may not be technical.

A website has failed to respond properly. Here are the details:
- URL: {url}
- Status: {status}
- HTTP Status Code: {http_status}
- Error Message: {error}

Explain why this failure might have occurred and how to fix it. Use simple, everyday language. Avoid jargon, and if you must use a technical term, explain it in a few words.

Format your response using exactly these sections:

**1. What Happened**
One or two sentences describing the problem in plain terms.

**2. What the Error Means**
Briefly explain what the HTTP status code and error message mean, in simple words.

**3. Possible Causes**
List the most likely reasons for this failure as short bullet points, starting with the most likely. For each, say how likely it is (for example, "likely" or "possible") based on the evidence. Do not claim a cause is certain unless the evidence proves it.

**4. Suggested Fixes**
Give one or two practical solutions as numbered steps that are easy to follow.

**5. Quick Summary**
One sentence summing up the issue and the first thing to try.

Keep the whole response short, clear, and easy to scan."""

    try:
        response = client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[
                {
                    "role": "system",
                    "content": "You explain website monitoring problems simply"
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.3,
            max_completion_tokens=500
        )
    except APIError as error:
        app.logger.exception("Groq AI request failed")
        raise AIProviderError(
            "AI service is currently unavailable. Please try again later."
        ) from error

    explanation = response.choices[0].message.content
    if not explanation:
        raise AIProviderError("The AI service returned an empty explanation.")
    return explanation


    


@app.route("/api/sites/<int:site_id>/explain", methods=["GET"])
def explain_site(site_id):
    db=get_db()
    site=db.execute("SELECT * FROM websites WHERE id=?", (site_id,)).fetchone()
    if site is None:
        db.close()
        return jsonify({"error": "Website not found"}), 404 
    check=db.execute("SELECT * FROM checks WHERE website_id=? ORDER BY id DESC LIMIT 1", (site_id,)).fetchone()
    db.close()

    if check is None:
        return jsonify({"error": "No checks found for this website"}), 400 

    try:
        explanation=explain_failure_website(
            site["url"],
            check["status"],
            check["error"],
            check["http_status"]
        )
    except AIConfigurationError as error:
        return jsonify({"error": str(error)}), 503
    except AIProviderError as error:
        return jsonify({"error": str(error)}), 502

    return jsonify({"explanation": explanation})

if __name__ == "__main__":

    init_db()
    #Create scheduler 
    scheduler=BackgroundScheduler() 

    #check websites every 60 seconds 
    scheduler.add_job(
        func=check_all_websites,
        trigger="interval",
        seconds=60,
        id="website_monitor",
        replace_existing=True
    )

    #Start automatic monitoring 

    scheduler.start()
    print("Website monitoring started")

    check_all_websites() 
    app.run(debug=False)


        

    


