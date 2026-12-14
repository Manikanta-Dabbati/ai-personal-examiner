/* ==========================================================================
   AI Personal Examiner -- frontend script
   Reusable helpers: API requests, rendering, states, theme.
   No business logic lives here -- all decisions come from the REST API.
   ========================================================================== */

"use strict";

/* ---------------------------------------------------------------------------
 * Theme (light/dark, remembered per browser)
 * ------------------------------------------------------------------------ */
function initTheme() {
  const saved = localStorage.getItem("examiner-theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = saved || (prefersDark ? "dark" : "light");
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("examiner-theme", next);
}

/* ---------------------------------------------------------------------------
 * API layer -- the ONLY place fetch() is called
 * ------------------------------------------------------------------------ */
class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function apiFetch(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (networkErr) {
    throw new ApiError("Cannot reach the examiner server. Check your connection and try again.", 0);
  }

  let data = null;
  try { data = await response.json(); } catch { /* non-JSON body */ }

  if (!response.ok) {
    const detail = data && data.detail ? data.detail : `Request failed (${response.status}).`;
    throw new ApiError(detail, response.status);
  }
  return data;
}

const api = {
  health: () => apiFetch("/api/health"),
  topics: () => apiFetch("/exam/topics"),
  startExam: (name, topic, difficulty) =>
    apiFetch("/exam/start", { method: "POST", body: JSON.stringify({ name, topic, difficulty }) }),
  nextQuestion: (userId, sessionId) =>
    apiFetch("/exam/question", { method: "POST", body: JSON.stringify({ user_id: userId, session_id: sessionId }) }),
  submitAnswer: (userId, sessionId, questionId, answer) =>
    apiFetch("/exam/answer", {
      method: "POST",
      body: JSON.stringify({ user_id: userId, session_id: sessionId, question_id: questionId, answer }),
    }),
  history: (userId) => apiFetch(`/exam/history/${userId}`),
  progress: (userId) => apiFetch(`/exam/progress/${userId}`),
  analysis: (userId) => apiFetch(`/exam/analysis/${userId}`),
};

/* ---------------------------------------------------------------------------
 * Small DOM helpers + shared renderers
 * ------------------------------------------------------------------------ */
const $ = (sel) => document.querySelector(sel);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function showBanner(message) {
  const banner = $("#error-banner");
  if (!banner) { alert(message); return; }
  banner.querySelector("span").textContent = message;
  banner.classList.remove("hidden");
  banner.scrollIntoView({ behavior: "smooth", block: "center" });
}

function hideBanner() {
  const banner = $("#error-banner");
  if (banner) banner.classList.add("hidden");
}

function setLoading(container, message) {
  container.innerHTML =
    '<div class="state"><div class="spinner"></div><div class="loading-text">' +
    escapeHtml(message) +
    "</div></div>";
}

function setState(container, icon, title, subtitle, isError) {
  container.innerHTML =
    '<div class="state' + (isError ? " error" : "") + '"><span class="icon">' +
    icon + '</span><div class="loading-text">' + escapeHtml(title) + "</div>" +
    (subtitle ? '<div style="margin-top:6px">' + escapeHtml(subtitle) + "</div>" : "") +
    "</div>";
}

function difficultyBadge(difficulty) {
  const d = (difficulty || "").toLowerCase();
  return '<span class="badge badge-' + escapeHtml(d) + '">' + escapeHtml(d || "?") + "</span>";
}

function topicBadge(topic) {
  const label = { python: "Python", sql: "SQL", dsa: "DSA", django: "Django", fastapi: "FastAPI", javascript: "JavaScript" }[topic] || topic;
  return '<span class="badge badge-topic">' + escapeHtml(label) + "</span>";
}

function scorePill(score) {
  if (score === null || score === undefined) return '<span class="badge badge-status">pending</span>';
  const cls = score >= 8 ? "high" : score >= 5 ? "mid" : "low";
  return '<span class="score-pill ' + cls + '">' + Number(score).toFixed(1) + "/10</span>";
}

function barClass(avg) {
  return avg >= 7 ? "good" : avg >= 4.5 ? "warn" : "bad";
}

function examinerModeBadge(mode) {
  return mode === "mock"
    ? '<span class="badge badge-demo" title="Running without an LLM API key">DEMO MODE</span>'
    : '<span class="badge badge-live">AI LIVE</span>';
}

function currentUser() {
  try { return JSON.parse(sessionStorage.getItem("examiner-user") || "null"); } catch { return null; }
}

function setCurrentUser(user) {
  sessionStorage.setItem("examiner-user", JSON.stringify(user));
}

/* ---------------------------------------------------------------------------
 * Navbar (shared across pages)
 * ------------------------------------------------------------------------ */
function renderNavbar(active) {
  const user = currentUser();
  const navbar = $("#navbar");
  if (!navbar) return;
  navbar.innerHTML =
    '<a class="brand" href="index.html"><span class="logo">🎓</span>AI Personal Examiner</a>' +
    '<nav class="nav-links">' +
    '<a href="index.html"' + (active === "home" ? ' class="active"' : "") + ">Start</a>" +
    '<a href="exam.html"' + (active === "exam" ? ' class="active"' : "") + ">Exam</a>" +
    '<a href="dashboard.html"' + (active === "dashboard" ? ' class="active"' : "") + ">Dashboard</a>" +
    '<a href="result.html"' + (active === "result" ? ' class="active"' : "") + ">Analysis</a>" +
    (user ? '<span class="badge badge-status">👤 ' + escapeHtml(user.name) + "</span>" : "") +
    '<button class="btn btn-secondary" id="theme-toggle" style="min-height:38px;padding:6px 12px">🌗</button>' +
    "</nav>";
  $("#theme-toggle").addEventListener("click", toggleTheme);
}

/* ---------------------------------------------------------------------------
 * Page controllers (each page calls its own init from script.js)
 * ------------------------------------------------------------------------ */
function registerPage(name, initFn) {
  document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    renderNavbar(name);
    try { initFn(); } catch (err) { console.error(err); showBanner("Page failed to initialize."); }
  });
}

/* ============================= HOME PAGE ================================= */
function initHomePage() {
  const form = $("#start-form");
  if (!form) return;

  let selectedTopic = null;
  let selectedDifficulty = "easy";

  const topicGrid = $("#topic-grid");
  const diffGrid = $("#difficulty-grid");

  setLoading(topicGrid, "Loading topics...");

  api.topics()
    .then((data) => {
      topicGrid.innerHTML = "";
      data.topics.forEach((t) => {
        const option = el("div", "topic-option", t.label);
        option.appendChild(el("small", null, t.description));
        option.addEventListener("click", () => {
          topicGrid.querySelectorAll(".topic-option").forEach((n) => n.classList.remove("selected"));
          option.classList.add("selected");
          selectedTopic = t.id;
          hideBanner();
        });
        topicGrid.appendChild(option);
      });
    })
    .catch((err) => {
      setState(topicGrid, "⚠", "Could not load topics", err.message, true);
      showBanner(err.message);
    });

  ["easy", "medium", "hard"].forEach((level) => {
    const option = el("div", "difficulty-option" + (level === selectedDifficulty ? " selected" : ""), level.toUpperCase());
    option.addEventListener("click", () => {
      diffGrid.querySelectorAll(".difficulty-option").forEach((n) => n.classList.remove("selected"));
      option.classList.add("selected");
      selectedDifficulty = level;
    });
    diffGrid.appendChild(option);
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    hideBanner();

    const name = $("#name-input").value.trim();
    if (!name) { showBanner("Please enter your name."); return; }
    if (!selectedTopic) { showBanner("Please choose a topic."); return; }

    const submitBtn = form.querySelector("button[type=submit]");
    submitBtn.disabled = true;
    submitBtn.textContent = "Preparing your exam...";

    try {
      const data = await api.startExam(name, selectedTopic, selectedDifficulty);
      setCurrentUser({ userId: data.user_id, sessionId: data.session_id, name: data.name, topic: data.topic, mode: data.examiner_mode });
      window.location.href = "exam.html";
    } catch (err) {
      showBanner(err.message);
      submitBtn.disabled = false;
      submitBtn.textContent = "START EXAM";
    }
  });
}

/* ============================= EXAM PAGE ================================= */
function initExamPage() {
  const questionCard = $("#question-card");
  const user = currentUser();
  if (!user || !user.sessionId) {
    setState(questionCard, "📋", "No active exam", "Start an exam from the home page first.", false);
    $("#exam-actions").innerHTML = '<a class="btn btn-primary" href="index.html">GO TO START PAGE</a>';
    return;
  }

  renderDemoBanner(user.mode);

  let currentQuestion = null;
  let lastEvaluation = null;

  function renderDemoBanner(mode) {
    const slot = $("#demo-banner-slot");
    if (!slot) return;
    slot.innerHTML =
      mode === "mock"
        ? '<div class="demo-banner">🧪 Demo mode: no API key configured, so a built-in mock examiner is answering. Set GEMINI_API_KEY in .env for real AI.</div>'
        : "";
  }

  function showQuestion(q, difficultyReason) {
    currentQuestion = q;
    lastEvaluation = null;
    hideBanner();

    const pct = Math.round(((q.question_number - 1) / q.total_questions) * 100);
    $("#progress-fill").style.width = pct + "%";
    $("#question-counter").innerHTML =
      "Question " + q.question_number + " <span>of " + q.total_questions + "</span>";

    questionCard.innerHTML =
      '<div class="meta-row">' +
      topicBadge(q.topic) + difficultyBadge(q.difficulty) +
      '<span class="badge badge-status">' + escapeHtml(q.concept) + "</span></div>" +
      '<div class="question-text">' + escapeHtml(q.question_text) + "</div>" +
      '<div class="concept-chip">Concept: ' + escapeHtml(q.concept) + "</div>" +
      (difficultyReason ? '<div class="difficulty-note">🧠 ' + escapeHtml(difficultyReason) + "</div>" : "") +
      '<div class="answer-area" style="margin-top:18px">' +
      '<div class="field"><label for="answer-input">Your answer</label>' +
      '<textarea id="answer-input" placeholder="Write your answer... include definitions, examples and trade-offs for full marks."></textarea></div></div>' +
      '<div style="margin-top:16px;display:flex;gap:12px;flex-wrap:wrap">' +
      '<button class="btn btn-primary" id="submit-answer">SUBMIT ANSWER</button>' +
      '<a class="btn btn-secondary" href="dashboard.html">Dashboard</a>' +
      '<a class="btn btn-secondary" href="result.html">Analysis</a></div>';

    $("#submit-answer").addEventListener("click", submitAnswer);
  }

  function showEvaluation(result) {
    lastEvaluation = result;
    const pct = Math.round((result.score / 10) * 100);
    const good = (result.correct_points || []).map((p) => '<li class="good">' + escapeHtml(p) + "</li>").join("") ||
      '<li class="none">Nothing confirmed correct yet.</li>';
    const miss = (result.missing_points || []).map((p) => '<li class="miss">' + escapeHtml(p) + "</li>").join("") ||
      '<li class="none">No major gaps detected.</li>';

    questionCard.innerHTML =
      '<div class="feedback-header">' +
      '<div class="score-ring" style="--p:' + pct + '"><div class="value">' + result.score + '<small>/ 10</small></div></div>' +
      '<div><div style="font-weight:700;font-size:1.15rem;margin-bottom:6px">Examiner evaluation</div>' +
      '<div class="meta-row">' + examinerModeBadge(result.examiner_mode) +
      difficultyBadge(result.next_difficulty) +
      '<span class="badge badge-status">next difficulty</span></div>' +
      (result.difficulty_reason ? '<div class="difficulty-note">🧠 ' + escapeHtml(result.difficulty_reason) + "</div>" : "") +
      "</div></div>" +
      '<div class="points-grid"><div><h3 class="card-title" style="font-size:0.95rem">Correct concepts</h3>' +
      '<ul class="points-list">' + good + "</ul></div>" +
      '<div><h3 class="card-title" style="font-size:0.95rem">Missing concepts</h3>' +
      '<ul class="points-list">' + miss + "</ul></div></div>" +
      '<div class="feedback-quote"><span class="label">Examiner feedback</span>' + escapeHtml(result.feedback) + "</div>" +
      '<div style="margin-top:18px;display:flex;gap:12px;flex-wrap:wrap">' +
      '<button class="btn btn-primary" id="next-question-btn">' +
      (result.exam_completed ? "FINISH EXAM" : "NEXT QUESTION") + "</button></div>";

    $("#next-question-btn").addEventListener("click", () => {
      if (result.exam_completed) {
        window.location.href = "result.html";
      } else if (result.next_question) {
        showQuestion(result.next_question, result.difficulty_reason);
      } else {
        loadQuestion();
      }
    });
  }

  async function submitAnswer() {
    const textarea = $("#answer-input");
    const answer = textarea ? textarea.value.trim() : "";
    if (!answer) { showBanner("Please write an answer before submitting."); return; }
    if (!currentQuestion) return;

    hideBanner();
    setLoading(questionCard, "Examiner is evaluating your answer...");
    $("#progress-fill").style.width =
      Math.round((currentQuestion.question_number / currentQuestion.total_questions) * 100) + "%";

    try {
      const result = await api.submitAnswer(user.userId, user.sessionId, currentQuestion.id, answer);
      showEvaluation(result);
    } catch (err) {
      showBanner(err.message);
      loadQuestion(); // restore the question so the user can retry
    }
  }

  async function loadQuestion() {
    setLoading(questionCard, "Examiner is preparing your question...");
    try {
      const data = await api.nextQuestion(user.userId, user.sessionId);
      if (data.exam_completed || !data.question) {
        window.location.href = "result.html";
        return;
      }
      showQuestion(data.question, data.difficulty_reason);
    } catch (err) {
      setState(questionCard, "📡", "Unable to reach the AI examiner right now. Please try again.", err.message, true);
      $("#exam-actions").innerHTML = '<button class="btn btn-primary" onclick="location.reload()">TRY AGAIN</button>';
    }
  }

  loadQuestion();
}

/* ========================== DASHBOARD PAGE =============================== */
function initDashboardPage() {
  const root = $("#dashboard-root");
  const user = currentUser();

  const userId = user ? user.userId : null;
  const nameInputWrap = $("#user-picker");
  if (!userId) {
    // No stored user: offer a simple id picker.
    if (nameInputWrap) nameInputWrap.classList.remove("hidden");
  }

  function fmt(val) { return val === null || val === undefined ? "–" : val; }

  async function load(uid) {
    setLoading($("#loading-slot"), "Loading your progress...");
    try {
      const [progress, history] = await Promise.all([api.progress(uid), api.history(uid)]);
      render(uid, progress, history);
    } catch (err) {
      $("#loading-slot").innerHTML = "";
      if (err.status === 404) {
        setState(root, "🔍", "No history found for this user yet.", "Start an exam first -- your progress will appear here.", false);
      } else {
        setState(root, "⚠", "Could not load progress", err.message, true);
      }
    }
  }

  function render(uid, progress, history) {
    $("#loading-slot").innerHTML = "";
    const inner = $("#dashboard-inner");
    if (inner) inner.style.display = "";
    $("#dashboard-title").textContent = progress.name + "'s Progress Dashboard";
    $("#dashboard-user-slot").innerHTML =
      examinerModeBadge(progress.examiner_mode || (currentUser() || {}).mode || "mock");

    $("#stats-grid").innerHTML =
      statCard("Total questions", progress.total_questions, "answered so far") +
      statCard("Average score", progress.overall_average.toFixed(1) + "/10", "all topics") +
      statCard("Current difficulty", progress.current_difficulty.toUpperCase(), "adaptive level") +
      statCard("Strongest topic", fmt(progress.strongest_topic), progress.weakest_topic ? "weakest: " + progress.weakest_topic : "");

    // Topic bars
    const topicWrap = $("#topic-bars");
    if (!progress.topic_scores.length) {
      topicWrap.innerHTML = '<div class="state">No answered questions yet.</div>';
    } else {
      topicWrap.innerHTML = progress.topic_scores
        .map(
          (t) =>
            '<div class="bar-row"><div class="bar-head"><span>' + escapeHtml(t.label) +
            "</span><span>" + t.percentage + "% · " + t.questions_attempted + " Qs</span></div>" +
            '<div class="bar-track"><div class="bar-fill ' + barClass(t.average_score) + '" style="width:' + t.percentage + '%"></div></div></div>'
        )
        .join("");
    }

    // Mastered concepts
    const masteredWrap = $("#mastered-list");
    if (!progress.mastered_concepts.length) {
      masteredWrap.innerHTML = '<div class="state">Nothing mastered yet -- score 8+ twice on a concept.</div>';
    } else {
      masteredWrap.innerHTML =
        progress.mastered_concepts
          .map((c) => '<div class="concept-card"><div><div class="name">✓ ' + escapeHtml(c.concept) + "</div>" +
            '<div class="meta">' + escapeHtml(c.topic) + " · avg " + c.average_score.toFixed(1) + "/10 · " + c.attempts + " attempts</div></div>" +
            '<span class="badge badge-easy">' + escapeHtml(c.status) + "</span></div>")
          .join("") +
        '<div class="mastered-note">These concepts are already strong, so the examiner will focus on deeper questions instead of repeating basic definitions.</div>';
    }

    // Weak areas
    const weakWrap = $("#weak-list");
    if (!progress.weak_concepts.length) {
      weakWrap.innerHTML = '<div class="state">No weak areas detected yet. 🎉</div>';
    } else {
      weakWrap.innerHTML = progress.weak_concepts
        .map(
          (c) =>
            '<div class="concept-card"><div><div class="name">⚠ ' + escapeHtml(c.concept) + "</div>" +
            '<div class="meta">' + escapeHtml(c.topic) + " · avg " + c.average_score.toFixed(1) + "/10 · " + c.attempts + " attempts</div>" +
            '<div class="practice">💡 ' + escapeHtml(c.suggested_practice || "Practice with practical scenarios.") + "</div></div>" +
            '<span class="badge badge-hard">' + escapeHtml(c.status) + "</span></div>"
        )
        .join("");
    }

    // History table
    const tbody = $("#history-tbody");
    const rows = history.items.slice(0, 50);
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="state">No exam history yet.</td></tr>';
    } else {
      tbody.innerHTML = rows
        .map(
          (item) =>
            "<tr><td>" + new Date(item.date).toLocaleDateString() + "</td>" +
            "<td>" + topicBadge(item.topic) + "</td>" +
            "<td>" + difficultyBadge(item.difficulty) + "</td>" +
            "<td>" + escapeHtml(item.concept) + '<div style="font-size:0.8rem;color:var(--text-muted)">' + escapeHtml(item.question_text) + "</div></td>" +
            "<td>" + scorePill(item.score) + "</td>" +
            "<td style=\"max-width:260px;font-size:0.82rem\">" + escapeHtml(item.feedback || "") + "</td></tr>"
        )
        .join("");
    }
  }

  function statCard(label, value, sub) {
    return '<div class="stat-card"><div class="label">' + escapeHtml(label) + "</div>" +
      '<div class="value">' + escapeHtml(String(value)) + "</div>" +
      '<div class="sub">' + escapeHtml(sub || "") + "</div></div>";
  }

  const pickerBtn = $("#load-user-btn");
  if (pickerBtn) {
    pickerBtn.addEventListener("click", () => {
      const val = parseInt($("#user-id-input").value, 10);
      if (!val || val < 1) { showBanner("Enter a valid numeric user id."); return; }
      load(val);
    });
  }

  if (userId) load(userId);
}

/* ============================ RESULT PAGE ============================ */
function initResultPage() {
  const root = $("#result-root");
  const user = currentUser();
  const userId = user ? user.userId : null;
  const picker = $("#user-picker");
  if (!userId && picker) picker.classList.remove("hidden");

  async function load(uid) {
    setLoading($("#loading-slot"), "Analyzing what the examiner learned about you...");
    try {
      const analysis = await api.analysis(uid);
      render(analysis);
    } catch (err) {
      $("#loading-slot").innerHTML = "";
      if (err.status === 404) {
        setState(root, "🔍", "No exam data yet.", "Complete an exam and your personalized analysis will appear here.", false);
      } else {
        setState(root, "⚠", "Could not load analysis", err.message, true);
      }
    }
  }

  function render(a) {
    $("#loading-slot").innerHTML = "";
    const inner = $("#result-inner");
    if (inner) inner.style.display = "";
    $("#result-title").textContent = "WHAT MY EXAMINER LEARNED ABOUT " + a.name.toUpperCase();
    $("#demo-slot").innerHTML = a.examiner_mode === "mock"
      ? '<div class="demo-banner">🧪 Demo mode: this observation was derived from stored scores without an LLM. Add GEMINI_API_KEY to .env for the full AI-written analysis.</div>'
      : "";

    $("#observation").textContent = a.observation || "The examiner has not learned enough yet -- answer more questions.";

    $("#stats-grid").innerHTML =
      '<div class="stat-card"><div class="label">Total questions</div><div class="value">' + a.total_questions + '</div><div class="sub">answered</div></div>' +
      '<div class="stat-card"><div class="label">Overall average</div><div class="value">' + a.overall_average.toFixed(1) + '/10</div><div class="sub">recent: ' + a.recent_average.toFixed(1) + '/10</div></div>' +
      '<div class="stat-card"><div class="label">Recommended difficulty</div><div class="value">' + escapeHtml(a.recommended_difficulty.toUpperCase()) + '</div><div class="sub">for your next exam</div></div>' +
      '<div class="stat-card"><div class="label">Examiner mode</div><div class="value" style="font-size:1.1rem;margin-top:14px">' +
      (a.examiner_mode === "mock" ? "DEMO" : "AI LIVE") + "</div></div>";

    // Strengths / weaknesses
    $("#strengths-list").innerHTML = a.strengths.length
      ? a.strengths.map((s) => '<li class="good">✓ ' + escapeHtml(s) + "</li>").join("")
      : '<li class="none">Not enough data yet.</li>';
    $("#weaknesses-list").innerHTML = a.weaknesses.length
      ? a.weaknesses.map((s) => '<li class="miss">⚠ ' + escapeHtml(s) + "</li>").join("")
      : '<li class="none">No weak areas detected yet. 🎉</li>';

    // Strategy
    const s = a.strategy || {};
    $("#strategy-bars").innerHTML =
      strategyBar("Weak Areas", s.weak_areas, "bad") +
      strategyBar("New Concepts", s.new_concepts, "warn") +
      strategyBar("Revision", s.revision, "good");
    $("#strategy-reason").textContent = a.recommended_focus || "";

    // Learning profile
    const lp = a.learning_profile || {};
    $("#profile-bars").innerHTML =
      profileBar("Technical Knowledge", lp.technical_knowledge) +
      profileBar("Concept Retention", lp.concept_retention) +
      profileBar("Practical Application", lp.practical_application) +
      profileBar("Explanation Quality", lp.explanation_quality) +
      '<div class="bar-row"><div class="bar-head"><span>Question Difficulty</span><span>' +
      escapeHtml(lp.question_difficulty || "–") + "</span></div></div>";

    // Recent scores sparkline-ish
    $("#recent-scores").innerHTML = a.recent_scores.length
      ? a.recent_scores.map((v) => '<span class="score-pill ' + (v >= 8 ? "high" : v >= 5 ? "mid" : "low") + '">' + v + "</span>").join(" ")
      : '<span class="none">No scores yet.</span>';
  }

  function strategyBar(label, pct, cls) {
    const p = pct === undefined ? 0 : pct;
    return '<div class="bar-row"><div class="bar-head"><span>' + label + "</span><span>" + p + '%</span></div>' +
      '<div class="bar-track"><div class="bar-fill ' + cls + '" style="width:' + p + '%"></div></div></div>';
  }

  function profileBar(label, pct) {
    const p = pct === undefined ? 0 : pct;
    return '<div class="bar-row"><div class="bar-head"><span>' + label + "</span><span>" + p + '%</span></div>' +
      '<div class="bar-track"><div class="bar-fill" style="width:' + p + '%"></div></div></div>';
  }

  const pickerBtn = $("#load-user-btn");
  if (pickerBtn) {
    pickerBtn.addEventListener("click", () => {
      const val = parseInt($("#user-id-input").value, 10);
      if (!val || val < 1) { showBanner("Enter a valid numeric user id."); return; }
      load(val);
    });
  }

  if (userId) load(userId);
}
