document.addEventListener("DOMContentLoaded", () => {
    const main = document.getElementById("main");
    const toggle = document.getElementById("toggle-nav-sidebar");
    const sidebar = document.getElementById("nav-sidebar");

    if (!main || !toggle || !sidebar) {
        return;
    }

    const mobileNavigation = window.matchMedia("(max-width: 767px)");
    if (mobileNavigation.matches && main.classList.contains("shifted")) {
        toggle.click();
    }

    main.addEventListener("click", (event) => {
        if (
            mobileNavigation.matches
            && event.target === main
            && main.classList.contains("shifted")
        ) {
            toggle.click();
        }
    });
});
