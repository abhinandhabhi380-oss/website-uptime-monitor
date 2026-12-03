let responseChart = null;

// Safely display website URLs
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}


// 1. Load all websites
async function loadWebsites() {
    try {
        const response = await fetch("/api/sites");

        if (!response.ok) {
            throw new Error("Could not load websites");
        }

        const websites = await response.json();

        const websiteList = document.getElementById("websiteList");
        const chartSelect = document.getElementById("chartWebsite");
        const previousSelection=chartSelect.value;

        websiteList.innerHTML = "";
        chartSelect.innerHTML = '<option value="">Select a website</option>';


        let up = 0;
        let down = 0;
        let uptimeTotal = 0;

        websites.forEach(site => {

            if (site.status === "UP") up++;
            if (site.status === "DOWN") down++;

            uptimeTotal += Number(site.uptime || 0);

            const card = document.createElement("div");
            card.className = "website-card";

            card.innerHTML = `
                <div>
                    <h3>${escapeHtml(site.url)}</h3>
                    <span class="status ${site.status}">
                        ${escapeHtml(site.status)}
                    </span>
                    <p>Response time: ${
                        site.response_time !== null
                        ? escapeHtml(site.response_time) + " ms"
                        : "Not checked"
                    }</p>
                    <p>Uptime: ${Number(site.uptime).toFixed(2)}%</p>
                </div>

                <div class="website-actions">
                    <button class="check-btn"
                        onclick="checkWebsite(${site.id})">
                        Check
                    </button>

                    <button class="delete-btn"
                        onclick="deleteWebsite(${site.id})">
                        Remove
                    </button>

                    <button class="check-btn" onclick="explainWebsite(${site.id})">
                    AI Explain button
                    </button>
                </div>
            `;

            websiteList.appendChild(card);

            const option = document.createElement("option");
            option.value = site.id;
            option.textContent = site.url;

            chartSelect.appendChild(option);
        });

        if (websites.some(site => String(site.id) === previousSelection)) {
            chartSelect.value = previousSelection;
        }

        if (websites.length === 0) {
            websiteList.textContent = "No websites added yet.";
        }

        document.getElementById("totalSites").textContent =
            websites.length;

        document.getElementById("upSites").textContent = up;

        document.getElementById("downSites").textContent = down;

        const average = websites.length
            ? uptimeTotal / websites.length
            : 0;

        document.getElementById("averageUptime").textContent =
            average.toFixed(2) + "%";

        if (websites.length > 0) {
            loadChart();
        }

    } catch (error) {
        document.getElementById("websiteList").textContent =
            "Error loading websites: " + error.message;
    }
}


// 2. Add a new website
async function addWebsite() {

    const input = document.getElementById("websiteUrl");
    const message = document.getElementById("message");

    const url = input.value.trim();

    if (!url) {
        message.textContent = "Please enter a website URL.";
        return;
    }

    try {
        const response = await fetch("/api/sites", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ url: url })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Could not add website");
        }

        message.textContent = "Website added successfully!";

        input.value = "";

        await loadWebsites();

        await checkWebsite(result.id);

    } catch (error) {
        message.textContent = error.message;
    }
}


// 3. Remove a website
async function deleteWebsite(id) {

    if (!confirm("Are you sure you want to remove this website?")) {
        return;
    }

    try {
        const response = await fetch(`/api/sites/${id}`, {
            method: "DELETE"
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Delete failed");
        }

        await loadWebsites();

    } catch (error) {
        alert(error.message);
    }
}


// 4. Manually check a website
async function checkWebsite(id) {

    try {
        const response = await fetch(`/api/sites/${id}/check`, {
            method: "POST"
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Check failed");
        }

        await loadWebsites();
        await loadChart();

    } catch (error) {
        alert(error.message);
    }
}


// 5. Load response-time history
async function loadChart() {

    const id = document.getElementById("chartWebsite").value;

    if (!id) {
        if (responseChart) {
            responseChart.destroy();
            responseChart = null;
        }
        return;
    }

    try {
        const response = await fetch(`/api/sites/${id}/history`);

        if (!response.ok) {
            throw new Error("Could not load history");
        }

        const history = await response.json();

        const labels = history.map(item =>
            new Date(item.checked_at.replace(" ", "T"))
                .toLocaleTimeString()
        );

        const times = history.map(item => item.response_time);

        const ctx = document.getElementById("responseChart");

        if (responseChart) {
            responseChart.destroy();
        }

        responseChart = new Chart(ctx, {
            type: "line",

            data: {
                labels: labels,

                datasets: [{
                    label: "Response Time (ms)",
                    data: times,
                    borderColor: "#3b82f6",
                    backgroundColor: "rgba(59,130,246,0.15)",
                    fill: true,
                    tension: 0.3,
                    spanGaps: true
                }]
            },

            options: {
                responsive: true,
                maintainAspectRatio: false,

                plugins: {
                    legend: {
                        labels: {
                            color: "#f1f5f9"
                        }
                    }
                },

                scales: {
                    x: {
                        ticks: { color: "#94a3b8" }
                    },
                    y: {
                        beginAtZero: true,
                        title: {
                            display: true,
                            text: "Milliseconds",
                            color: "#94a3b8"
                        },
                        ticks: { color: "#94a3b8" }
                    }
                }
            }
        });

    } catch (error) {
        console.error(error);
    }
}


// 6. Start dashboard
loadWebsites();

// Refresh website information every 15 seconds
setInterval(loadWebsites, 15000);

async function explainWebsite(id) {
    try {
        const response = await fetch(`/api/sites/${id}/explain`);
        const result=await response.json();

        if (!response.ok) {
throw new Error(result.error || "Explaination failed");
        }

        alert("AI Failure Explanation: \n\n" + result.explanation);
    } catch (error) {
        alert(error.message);
    }
}