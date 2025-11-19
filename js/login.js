/**
 * Login and Registration Module
 * 
 * This module handles all authentication-related functionality for the chat application,
 * including user login, registration with invite code validation, and session management.
 * 
 * Features:
 * - User login with username and password authentication
 * - Invite code validation for controlled user registration
 * - User registration with form validation
 * - Automatic Modal service warmup after successful login
 * - Session token management via HTTP cookies
 * - Redirect handling after successful authentication
 * 
 * Dependencies:
 * - Requires DOM elements: login form, registration form, invite validation inputs
 * - Communicates with FastAPI backend via REST API endpoints
 * 
 * Author: Thomas Betz
 * License: MIT
 */
(function() {
  'use strict';

  // State
  let validatedInviteCode = null;

  // DOM elements
  const loginForm = document.getElementById("loginForm");
  const loginError = document.getElementById("loginError");
  const loginOverlay = document.getElementById("loginModal");
  const loginBox = document.querySelector(".modal-content");
  const closeBtn = document.getElementById("closeLoginModal");
  const inviteForm = document.getElementById("inviteForm");
  const inviteInput = document.getElementById("inviteCode");
  const inviteError = document.getElementById("inviteError");
  const registerSection = document.getElementById("registerSection");
  const regUsernameInput = document.getElementById("registerUsername");
  const regPasswordInput = document.getElementById("registerPassword");
  const registerBtn = document.getElementById("registerBtn");
  const registerError = document.getElementById("registerError");

  // Initialize if elements exist (only on chat.html)
  if (!loginForm) return;

  // Close on clicking outside the modal box
  if (loginOverlay && loginBox) {
    loginOverlay.addEventListener("click", (e) => {
      if (!loginBox.contains(e.target)) {
        loginOverlay.style.display = "none";
      }
    });
  }

  // Close on clicking the X
  if (closeBtn) {
    closeBtn.addEventListener("click", () => {
      if (loginOverlay) loginOverlay.style.display = "none";
    });
  }

  /**
   * Update register button state based on form validation.
   */
  function updateRegisterButtonState() {
    if (!registerBtn || !regUsernameInput || !regPasswordInput) return;
    const ok =
      !!validatedInviteCode &&
      regUsernameInput.value.trim().length > 0 &&
      regPasswordInput.value.length > 0;
    registerBtn.disabled = !ok;
  }

  /**
   * Validate invite code and reveal registration form.
   */
  if (inviteForm) {
    inviteForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (inviteError) inviteError.textContent = "";
      if (registerError) registerError.textContent = "";

      const code = inviteInput ? inviteInput.value.trim() : "";
      if (!code) return;

      try {
        const res = await fetch(
          `/api/validate-invite?code=${encodeURIComponent(code)}`
        );
        const msg = await res.json().catch(() => ({}));

        if (res.ok) {
          validatedInviteCode = code;
          if (inviteError) {
            inviteError.style.color = "green";
            inviteError.textContent = "Invite valid! You can now register.";
          }
          if (registerSection) registerSection.style.display = "block";
          if (inviteInput) inviteInput.readOnly = true;
          updateRegisterButtonState();
        } else {
          if (inviteError) {
            inviteError.style.color = "red";
            inviteError.textContent = msg.detail || "Invalid code, try again.";
          }
          validatedInviteCode = null;
          if (registerSection) registerSection.style.display = "none";
          updateRegisterButtonState();
        }
      } catch (err) {
        if (inviteError) {
          inviteError.style.color = "red";
          inviteError.textContent = "Network error validating invite.";
        }
      }
    });
  }

  if (regUsernameInput) {
    regUsernameInput.addEventListener("input", updateRegisterButtonState);
  }
  if (regPasswordInput) {
    regPasswordInput.addEventListener("input", updateRegisterButtonState);
  }

  /**
   * Submit registration form.
   */
  if (registerBtn) {
    registerBtn.addEventListener("click", async () => {
      if (registerError) registerError.textContent = "";

      const username = regUsernameInput ? regUsernameInput.value.trim() : "";
      const password = regPasswordInput ? regPasswordInput.value : "";
      if (!validatedInviteCode || !username || !password) return;

      registerBtn.disabled = true;

      try {
        const fd = new FormData();
        fd.append("username", username);
        fd.append("password", password);
        fd.append("invite_code", validatedInviteCode);

        const res = await fetch("/api/register", { method: "POST", body: fd });
        const data = await res.json().catch(() => ({}));

        if (!res.ok) {
          if (registerError) {
            registerError.textContent = data.detail || "Registration failed.";
          }
          registerBtn.disabled = false;
          return;
        }

        // Auto-login after successful registration
        try {
          const loginFd = new FormData();
          loginFd.append("username", username);
          loginFd.append("password", password);
          const loginRes = await fetch("/api/login", {
            method: "POST",
            body: loginFd,
          });
          const loginData = await loginRes.json().catch(() => ({}));
          if (loginRes.ok) {
            // Trigger warmup
            try {
              await fetch("/api/modal-warmup", { method: "POST" });
            } catch (e) {
              // Ignore warmup errors
            }
            // Redirect to chat page
            if (loginData.redirect) {
              window.location.href = loginData.redirect;
            } else {
              window.location.reload();
            }
            return;
          }
          if (registerError) {
            registerError.textContent = "Registered! Please log in.";
          }
        } catch {
          if (registerError) {
            registerError.textContent = "Registered! Please log in.";
          }
        } finally {
          registerBtn.disabled = false;
        }
      } catch (err) {
        if (registerError) {
          registerError.textContent = "Network error during registration.";
        }
        registerBtn.disabled = false;
      }
    });
  }

  /**
   * Handle login form submission.
   */
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const usernameInput = document.getElementById("username");
      const passwordInput = document.getElementById("password");
      
      if (!usernameInput || !passwordInput) return;
      
      const username = usernameInput.value;
      const password = passwordInput.value;

      const formData = new FormData();
      formData.append("username", username);
      formData.append("password", password);

      const res = await fetch("/api/login", { method: "POST", body: formData });

      let data;
      try {
        data = await res.json();
      } catch (e) {
        if (loginError) {
          loginError.textContent = "Login failed: server returned invalid JSON.";
        }
        return;
      }

      if (!res.ok) {
        if (loginError) {
          loginError.textContent = data.detail || "Login failed";
        }
        return;
      }

      // Trigger Modal warmup after successful login
      try {
        await fetch("/api/modal-warmup", { method: "POST" });
      } catch (e) {
        // Ignore warmup errors - don't block login
      }

      // Redirect to chat page after successful login
      if (data.redirect) {
        window.location.href = data.redirect;
      } else {
        // If already on chat page, reload to show chat interface
        window.location.reload();
      }
    });
  }
})();

