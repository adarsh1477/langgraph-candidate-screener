let activeTab = "paste";

function switchTab(tab) {
  activeTab = tab;
  document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
  event.target.classList.add("active");
  document.getElementById("pasteTab").classList.toggle("hidden", tab !== "paste");
  document.getElementById("uploadTab").classList.toggle("hidden", tab !== "upload");
}

function onFileSelect(event) {
  const file = event.target.files[0];
  if (!file) return;
  const nameEl = document.getElementById("fileName");
  nameEl.textContent = file.name;
  nameEl.classList.remove("hidden");
  document.getElementById("uploadBox").classList.add("has-file");
}

async function analyze() {
  const jd = document.getElementById("jd").value.trim();
  if (!jd) { alert("Please paste a job description."); return; }

  const btn = document.getElementById("analyzeBtn");
  const loader = document.getElementById("loader");
  const results = document.getElementById("results");

  btn.disabled = true;
  loader.classList.remove("hidden");
  results.classList.add("hidden");

  try {
    let data;

    if (activeTab === "paste") {
      const resume = document.getElementById("resume").value.trim();
      if (!resume) { alert("Please paste a resume."); return; }

      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_description: jd, candidate_resume: resume }),
      });
      if (!response.ok) throw new Error((await response.json()).detail || "Server error");
      data = await response.json();

    } else {
      const file = document.getElementById("resumeFile").files[0];
      if (!file) { alert("Please upload a resume file."); return; }

      const formData = new FormData();
      formData.append("job_description", jd);
      formData.append("resume_file", file);

      const response = await fetch("/api/analyze-file", { method: "POST", body: formData });
      if (!response.ok) throw new Error((await response.json()).detail || "Server error");
      data = await response.json();
    }

    renderResults(data);

  } catch (err) {
    alert("Error: " + err.message);
  } finally {
    btn.disabled = false;
    loader.classList.add("hidden");
  }
}

function renderResults(data) {
  const { extracted_skills, evaluation } = data;

  const card = document.getElementById("verdictCard");
  card.className = "verdict-card";
  const rec = evaluation.hire_recommendation.toLowerCase();
  if (rec.includes("strong yes") || rec === "yes") card.classList.add("green");
  else if (rec.includes("maybe")) card.classList.add("yellow");
  else card.classList.add("red");

  document.getElementById("overallScore").textContent = `${evaluation.overall_score}/100`;
  document.getElementById("recommendation").textContent = evaluation.hire_recommendation;
  document.getElementById("summary").textContent = evaluation.summary;

  document.getElementById("techSkills").innerHTML =
    extracted_skills.technical_skills.map(s => `<span class="tag">${s}</span>`).join("");
  document.getElementById("softSkills").innerHTML =
    extracted_skills.soft_skills.map(s => `<span class="tag">${s}</span>`).join("");
  document.getElementById("expYears").textContent = `${extracted_skills.experience_years} yrs`;

  const breakdown = document.getElementById("skillBreakdown");
  breakdown.innerHTML = evaluation.scores.map(s => {
    const pct = (s.score / 10) * 100;
    const color = pct >= 70 ? "#22c55e" : pct >= 40 ? "#eab308" : "#ef4444";
    return `
      <div class="skill-row">
        <div class="skill-header">
          <span class="skill-name">${s.skill}</span>
          <span class="skill-score">${s.score}/10</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${pct}%; background:${color};"></div>
        </div>
        <div class="skill-reasoning">${s.reasoning}</div>
      </div>`;
  }).join("");

  // Rejection email — only shown if score < 40
  const rejSection = document.getElementById("rejectionSection");
  if (data.rejection_email) {
    document.getElementById("rejectionEmail").innerHTML = `
      <div class="email-subject">Subject: ${data.rejection_email.subject}</div>
      <div class="email-body">${data.rejection_email.body.replace(/\n/g, "<br>")}</div>`;
    rejSection.classList.remove("hidden");
  } else {
    rejSection.classList.add("hidden");
  }

  document.getElementById("results").classList.remove("hidden");
  document.getElementById("results").scrollIntoView({ behavior: "smooth" });
}
