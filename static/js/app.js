/*
 * app.js — PRESENTATION TIER behaviour.
 *
 * 1. Client-side validation: checks fields BEFORE the form is sent, so the
 *    tenant gets instant feedback. (The server re-checks everything anyway.)
 * 2. Live safety banner: if the description mentions gas/smoke/sparks/flooding,
 *    show a "call 911" warning immediately.
 * 3. Character counter, "Analyzing…" loading state, mobile nav, dashboard
 *    auto-filter, copy-to-clipboard.
 *
 * Note: this file never calls an outside service. Every external call
 * (AI, weather) happens in Flask on the server.
 */
(function () {
  "use strict";

  // ---------- Validation rules (mirror services/triage.py) ----------
  const RULES = {
    required: (v) => (v.trim() ? "" : "This field is required."),
    name: (v) => (v.trim().length >= 2 && v.trim().length <= 80 ? "" : "Please enter your name (2–80 characters)."),
    email: (v) => (/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(v.trim()) ? "" : "Please enter a valid email address."),
    phone: (v) => ((v.match(/\d/g) || []).length >= 10 && (v.match(/\d/g) || []).length <= 15
      ? "" : "Please enter a phone number with at least 10 digits."),
    unit: (v) => (/^[A-Za-z0-9\- ]{1,10}$/.test(v.trim()) ? "" : "Unit should be letters/numbers only (max 10)."),
    description: (v) => {
      const len = v.trim().length;
      if (len < 15) return "Please describe the problem in a bit more detail (15+ characters).";
      if (len > 1000) return "Please keep the description under 1,000 characters.";
      return "";
    },
    money: (v) => {
      const s = v.replace(/[$,]/g, "").trim();
      if (!s) return "";
      const n = Number(s);
      return !isNaN(n) && n >= 0 && n <= 100000 ? "" : "Enter a number between 0 and 100,000.";
    },
    note: (v) => (v.length <= 500 ? "" : "Notes must be under 500 characters."),
  };

  function showError(input, message) {
    const field = input.closest(".field");
    if (!field) return;
    const slot = field.querySelector(".error-msg");
    field.classList.toggle("has-error", Boolean(message));
    if (slot) slot.textContent = message;
  }

  function validateInput(input) {
    const rule = RULES[input.dataset.rule];
    if (!rule) return true;
    const message = rule(input.value || "");
    showError(input, message);
    return !message;
  }

  document.querySelectorAll("form[data-validate]").forEach((form) => {
    const inputs = form.querySelectorAll("[data-rule]");

    // Validate a field when the user leaves it, and re-check as they fix it.
    inputs.forEach((input) => {
      input.addEventListener("blur", () => validateInput(input));
      input.addEventListener("input", () => {
        if (input.closest(".field")?.classList.contains("has-error")) validateInput(input);
      });
    });

    form.addEventListener("submit", (event) => {
      let firstBad = null;
      inputs.forEach((input) => {
        if (!validateInput(input) && !firstBad) firstBad = input;
      });
      if (firstBad) {
        event.preventDefault();          // stop the request from being sent
        firstBad.focus();
        return;
      }
      // Valid: show a loading state so the user knows the AI is working.
      const btn = form.querySelector("[data-loading-text]");
      if (btn) {
        btn.disabled = true;
        btn.classList.add("is-loading");
        btn.textContent = btn.dataset.loadingText;
      }
    });
  });

  // ---------- Character counter + live safety banner ----------
  const SAFETY = /\b(gas|smoke|sparks?|sparking|fire|burning|flood(ing|ed)?|burst|carbon monoxide|sewage)\b/i;
  const description = document.getElementById("description");
  const banner = document.getElementById("safety-banner");
  const counter = document.querySelector('[data-counter-for="description"]');

  function updateDescriptionUI() {
    if (!description) return;
    if (counter) {
      counter.textContent = `${description.value.length} / 1000`;
      counter.classList.toggle("counter-warn", description.value.length > 900);
    }
    if (banner) banner.classList.toggle("hidden", !SAFETY.test(description.value));
  }
  if (description) {
    description.addEventListener("input", updateDescriptionUI);
    updateDescriptionUI();
  }

  // ---------- Dashboard filters submit on change ----------
  document.querySelectorAll("form[data-autosubmit] select").forEach((sel) => {
    sel.addEventListener("change", () => sel.form.submit());
  });

  // ---------- Mobile nav ----------
  const toggle = document.querySelector("[data-nav-toggle]");
  const nav = document.querySelector("[data-nav]");
  if (toggle && nav) {
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }

  // ---------- Flash dismiss ----------
  document.querySelectorAll("[data-dismiss]").forEach((btn) => {
    btn.addEventListener("click", () => btn.closest(".flash").remove());
  });

  // ---------- Copy freeze notice ----------
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const el = document.getElementById(btn.dataset.copy);
      try {
        await navigator.clipboard.writeText(el.value);
      } catch (_) {
        el.select();
        document.execCommand("copy");
      }
      btn.textContent = "Copied ✓";
      setTimeout(() => (btn.textContent = "Copy notice"), 1800);
    });
  });
})();
