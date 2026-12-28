const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const errorNode = document.getElementById("auth-error");
const oauthNode = document.getElementById("oauth-buttons");

async function loadProviders() {
  if (!oauthNode) return;
  try {
    const providers = await fetch("/v1/auth/providers").then((response) => response.json());
    const buttons = [];
    if (providers.google) {
      buttons.push('<a class="button ghost" href="/v1/auth/oauth/google">Continue with Google</a>');
    }
    if (providers.github) {
      buttons.push('<a class="button ghost" href="/v1/auth/oauth/github">Continue with GitHub</a>');
    }
    oauthNode.innerHTML = buttons.join("");
  } catch (_error) {
    oauthNode.innerHTML = '<a class="button ghost" href="/v1/auth/oauth/google">Continue with Google</a>';
  }
}

if (loginForm) {
  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorNode.classList.add("hidden");
    try {
      await apiJson("/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: document.getElementById("email").value,
          password: document.getElementById("password").value,
        }),
      });
      window.location.href = "/app";
    } catch (error) {
      showError(errorNode, error.message);
    }
  });
}

if (registerForm) {
  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorNode.classList.add("hidden");
    try {
      await apiJson("/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({
          display_name: document.getElementById("display-name").value,
          email: document.getElementById("email").value,
          password: document.getElementById("password").value,
        }),
      });
      window.location.href = "/app";
    } catch (error) {
      showError(errorNode, error.message);
    }
  });
}

loadProviders().catch(() => {});
