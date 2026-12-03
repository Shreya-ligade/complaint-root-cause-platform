
const API = "http://127.0.0.1:8001";

let token = null;
let currentUser = null;

function $(id) {
    return document.getElementById(id);
}

function show(id, message) {
    const element = $(id);
    if (element) {
        element.textContent = message;
    }
}

function showError(id, error) {
    console.error(error);
    show(id, error.message || String(error));
}

async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };

    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }

    if (options.body && !(options.body instanceof FormData)) {
        headers["Content-Type"] = "application/json";
    }

    const response = await fetch(`${API}${path}`, {
        ...options,
        headers
    });

    if (response.status === 204) return null;

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        let message = data.detail || data.message || data;

        if (Array.isArray(message)) {
            message = message.map(item =>
                `${item.loc?.join(".") || "Error"}: ${item.msg || JSON.stringify(item)}`
            ).join("; ");
        } else if (typeof message !== "string") {
            message = JSON.stringify(message);
        }

        throw new Error(message || `API Error ${response.status}`);
    }

    return data;
}

// LOGIN
if ($("loginForm")) {
    $("loginForm").addEventListener("submit", async function(e) {
        e.preventDefault();
        show("loginMessage", "Logging in...");

        try {
            const result = await api("/auth/login", {
                method: "POST",
                body: JSON.stringify({
                    email: $("email").value.trim(),
                    password: $("password").value
                })
            });

            token = result.access_token;
            currentUser = result.role;

            $("loginForm").reset();
            $("loginSection").style.display = "none";

            if ($("registerSection")) {
                $("registerSection").style.display = "none";
            }

            $("dashboard").style.display = "block";
            show("loginMessage", "");

            await refreshDashboard();
            await loadComplaints();
            await loadRootCauses();

        } catch (error) {
            showError("loginMessage", error);
        }
    });
}

// LOGOUT
if ($("logoutBtn")) {
    $("logoutBtn").addEventListener("click", function() {
        token = null;
        currentUser = null;

        $("dashboard").style.display = "none";
        $("loginSection").style.display = "block";

        if ($("loginForm")) {
            $("loginForm").reset();
        }

        show("loginMessage", "You have logged out successfully.");
    });
}

// DASHBOARD
async function refreshDashboard() {
    try {
        const data = await api("/dashboard/summary");

        show("totalComplaints", data.total ?? 0);
        show("openComplaints", data.by_status?.open ?? 0);

        const rootCauses = await api("/rootcauses");
        show("rootCauseCount", rootCauses.length);

        show("dashboardMessage", "Dashboard updated successfully.");

    } catch (error) {
        showError("dashboardMessage", error);
    }
}

if ($("refreshBtn")) {
    $("refreshBtn").addEventListener("click", refreshDashboard);
}

// REGISTRATION
if ($("registerForm")) {
    $("registerForm").addEventListener("submit", async function(e) {
        e.preventDefault();
        show("registerMessage", "Creating your account...");

        try {
            const result = await api("/auth/register", {
                method: "POST",
                body: JSON.stringify({
                    name: $("registerName").value.trim(),
                    email: $("registerEmail").value.trim(),
                    password: $("registerPassword").value
                })
            });

            show(
                "registerMessage",
                result.message || "Registration successful! Please login."
            );

            $("registerForm").reset();
            $("registerSection").style.display = "none";
            $("loginSection").style.display = "block";

        } catch (error) {
            showError("registerMessage", error);
        }
    });
}

// SUBMIT COMPLAINT
if ($("complaintForm")) {
    $("complaintForm").addEventListener("submit", async function(e) {
        e.preventDefault();
        show("complaintMessage", "Submitting complaint...");

        try {
            const result = await api("/complaints", {
                method: "POST",
                body: JSON.stringify({
                    description:
                        $("complaintTitle").value.trim() +
                        ": " +
                        $("description").value.trim()
                })
            });

            show(
                "complaintMessage",
                `Complaint submitted successfully! ID: ${result.id}`
            );

            $("complaintForm").reset();

            await refreshDashboard();
            await loadComplaints();

        } catch (error) {
            showError("complaintMessage", error);
        }
    });
}

// LOAD COMPLAINTS
async function loadComplaints() {
    try {
        const data = await api("/complaints");
        const tbody = $("complaintsBody");

        if (!tbody) return;

        tbody.innerHTML = "";

        if (!data.items || data.items.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="4">No complaints found.</td>
                </tr>
            `;
            return;
        }

        data.items.forEach(complaint => {
            const row = document.createElement("tr");

            const values = [
                complaint.id,
                complaint.description,
                complaint.category || "Unclassified",
                complaint.status
            ];

            values.forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value ?? "";
                row.appendChild(cell);
            });

            tbody.appendChild(row);
        });

    } catch (error) {
        console.error("Complaint loading error:", error);
        show("dashboardMessage", error.message);
    }
}

if ($("loadComplaintsBtn")) {
    $("loadComplaintsBtn").addEventListener("click", loadComplaints);
}

// RUN ANALYSIS
if ($("analysisBtn")) {
    $("analysisBtn").addEventListener("click", async function() {
        show("analysisMessage", "Running root cause analysis...");

        try {
            const result = await api("/analysis/run", {
                method: "POST"
            });

            show(
                "analysisMessage",
                `Analysis completed! Method: ${result.method}; Clusters: ${result.clusters}`
            );

            await loadRootCauses();
            await refreshDashboard();

        } catch (error) {
            showError("analysisMessage", error);
        }
    });
}

// LOAD AND DISPLAY ROOT CAUSES
async function loadRootCauses() {
    try {
        const results = await api("/rootcauses");
        const container = $("analysisResults");

        if (!container) return;

        container.innerHTML = "";

        if (!results || results.length === 0) {
            container.textContent = "No root causes found yet.";
            return;
        }

        results.forEach(item => {
            const card = document.createElement("div");
            card.className = "card root-cause-card";

            const heading = document.createElement("h3");
            heading.textContent = item.cluster_label || "Issue Cluster";

            const size = document.createElement("p");
            size.textContent = `Complaints: ${item.cluster_size ?? "N/A"}`;

            const factor = document.createElement("p");
            factor.innerHTML = `<strong>Possible factor:</strong> ${item.factor || "Not identified"}`;

            const value = document.createElement("p");
            value.innerHTML = `<strong>Factor value:</strong> ${item.value || "N/A"}`;

            const verdict = document.createElement("p");
            verdict.innerHTML = `<strong>Status:</strong> ${item.verdict || "Candidate"}`;

            const toggleButton = document.createElement("button");
            toggleButton.textContent = "View Details";

            const details = document.createElement("div");
            details.style.display = "none";
            details.className = "root-cause-details";

            const facts = document.createElement("p");
            facts.innerHTML = `<strong>Evidence:</strong> ${item.facts || "No evidence available."}`;

            const association = document.createElement("p");
            association.innerHTML = `<strong>Association:</strong> ${item.association || "Not available."}`;

            const hypothesis = document.createElement("p");
            hypothesis.innerHTML = `<strong>Hypothesis:</strong> ${item.hypothesis || "Not available."}`;

            const action = document.createElement("p");
            action.innerHTML = `<strong>Recommended Action:</strong> ${item.recommended_action || "No action available."}`;

            details.appendChild(facts);
            details.appendChild(association);
            details.appendChild(hypothesis);
            details.appendChild(action);

            if (item.evidence && item.evidence.length > 0) {
                const evidenceHeading = document.createElement("h4");
                evidenceHeading.textContent = "Sample Complaints";
                details.appendChild(evidenceHeading);

                item.evidence.forEach(entry => {
                    const evidenceItem = document.createElement("p");
                    evidenceItem.textContent =
                        `Complaint #${entry.complaint_id}: ${entry.excerpt}`;
                    details.appendChild(evidenceItem);
                });
            }

            toggleButton.addEventListener("click", function() {
                const isHidden = details.style.display === "none";

                details.style.display = isHidden ? "block" : "none";
                toggleButton.textContent = isHidden ? "Hide Details" : "View Details";
            });

            card.appendChild(heading);
            card.appendChild(size);
            card.appendChild(factor);
            card.appendChild(value);
            card.appendChild(verdict);
            card.appendChild(toggleButton);
            card.appendChild(details);

            container.appendChild(card);
        });

    } catch (error) {
        showError("analysisMessage", error);
    }
}

// EXPORT COMPLAINTS
if ($("exportBtn")) {
    $("exportBtn").addEventListener("click", async function() {
        try {
            const response = await fetch(`${API}/export/complaints.csv`, {
                method: "GET",
                headers: {
                    "Authorization": `Bearer ${token}`
                }
            });

            if (!response.ok) {
                throw new Error("Unable to export complaints.");
            }

            const blob = await response.blob();
            const url = URL.createObjectURL(blob);

            const link = document.createElement("a");
            link.href = url;
            link.download = "complaints.csv";

            document.body.appendChild(link);
            link.click();
            link.remove();

            URL.revokeObjectURL(url);

        } catch (error) {
            alert(error.message);
        }
    });
}

console.log("Complaint Root Cause Platform loaded.");
console.log("Backend API:", API);
