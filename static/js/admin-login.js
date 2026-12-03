document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector(".password-toggle");
    const password = document.getElementById("id_password");

    if (!toggle || !password) {
        return;
    }

    toggle.addEventListener("click", () => {
        const isVisible = password.type === "text";
        password.type = isVisible ? "password" : "text";
        toggle.textContent = isVisible ? "Show" : "Hide";
        toggle.setAttribute("aria-pressed", String(!isVisible));
    });
});
