/* =========================================================
   NEAT DESIGNS — STOREFRONT BEHAVIOUR
   ------------------------------------------------------------
   Progressive enhancement only. Every interactive element in
   the markup works without JavaScript; this file adds the
   reference storefront behaviours on top:

     * reusable, accessible, auto-dismissing toast
     * "coming soon" handling for features the backend does
       not support yet
     * sticky header state
     * mobile navigation drawer
   ========================================================= */

(function () {
    "use strict";

    var COMING_SOON_MESSAGE =
        "This is coming soon! We're working on it.";

    var TOAST_DURATION = 3200;
    var TOAST_FADE = 230;

    /* ---------------------------------------------------------
       Toast host
       --------------------------------------------------------- */

    function getToastHost() {
        return document.getElementById("toastHost");
    }

    /**
     * Show a transient notification.
     *
     * The host carries aria-live="polite" so screen readers announce the
     * message without stealing focus. Each toast is also focusable while
     * visible so keyboard users can dismiss it early.
     */
    function showToast(message, options) {
        var host = getToastHost();
        var opts = options || {};

        if (!host) {
            return null;
        }

        var toast = document.createElement("div");
        toast.className = "toast" + (opts.variant ? " toast--" + opts.variant : "");
        toast.setAttribute("role", opts.variant === "error" ? "alert" : "status");
        toast.setAttribute("tabindex", "-1");

        var icon = document.createElement("span");
        icon.className = "toast__icon";
        icon.setAttribute("aria-hidden", "true");
        icon.innerHTML =
            '<svg viewBox="0 0 24 24" width="16" height="16" focusable="false">' +
            '<path d="M12 3.5l8.5 15h-17z" fill="none" stroke="currentColor" ' +
            'stroke-width="1.6" stroke-linejoin="round"></path>' +
            '<path d="M12 9.5v4.2M12 16.4v.1" fill="none" stroke="currentColor" ' +
            'stroke-width="1.8" stroke-linecap="round"></path></svg>';

        var text = document.createElement("span");
        text.className = "toast__text";
        text.textContent = message;

        var close = document.createElement("button");
        close.type = "button";
        close.className = "toast__close";
        close.setAttribute("aria-label", "Dismiss notification");
        close.innerHTML =
            '<svg viewBox="0 0 24 24" width="14" height="14" focusable="false">' +
            '<line x1="6" y1="6" x2="18" y2="18"></line>' +
            '<line x1="18" y1="6" x2="6" y2="18"></line></svg>';

        toast.appendChild(icon);
        toast.appendChild(text);
        toast.appendChild(close);
        host.appendChild(toast);

        var dismissed = false;

        function dismiss() {
            if (dismissed) {
                return;
            }
            dismissed = true;

            toast.classList.add("toast--out");

            window.setTimeout(function () {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
            }, TOAST_FADE);
        }

        close.addEventListener("click", dismiss);

        toast.addEventListener("mouseenter", function () {
            window.clearTimeout(toast._autoHide);
        });

        toast.addEventListener("mouseleave", function () {
            toast._autoHide = window.setTimeout(dismiss, 1200);
        });

        toast._autoHide = window.setTimeout(dismiss, TOAST_DURATION);

        return toast;
    }

    /**
     * Announce that a feature is not available yet.
     *
     * Used for wishlists, quick add, newsletters and any other reference
     * element the backend does not support. The element keeps its look and
     * stays reachable for assistive technology.
     */
    function showComingSoon(message) {
        return showToast(message || COMING_SOON_MESSAGE);
    }

    window.NeatDesigns = window.NeatDesigns || {};
    window.NeatDesigns.showToast = showToast;
    window.NeatDesigns.showComingSoon = showComingSoon;
    window.NeatDesigns.COMING_SOON_MESSAGE = COMING_SOON_MESSAGE;

    /* ---------------------------------------------------------
       Coming soon triggers
       --------------------------------------------------------- */

    function initComingSoon() {
        var triggers = document.querySelectorAll(
            "[data-coming-soon], .js-coming-soon"
        );

        Array.prototype.forEach.call(triggers, function (element) {
            element.addEventListener("click", function (event) {
                // Let real links and forms keep working.
                if (element.tagName === "A" && element.getAttribute("href")) {
                    var href = element.getAttribute("href");
                    if (href && href !== "#") {
                        return;
                    }
                }

                event.preventDefault();
                showComingSoon(element.getAttribute("data-coming-soon-message"));
            });

            // Intercept Enter/submit on placeholder forms (e.g. newsletter)
            // without breaking working forms.
            if (element.tagName === "FORM") {
                element.addEventListener("submit", function (event) {
                    event.preventDefault();
                    showComingSoon(
                        element.getAttribute("data-coming-soon-message")
                    );
                });
            }
        });

        // Footer and other placeholder anchors that point to "#" should also
        // announce that the feature is coming soon, without changing markup.
        var placeholderLinks = document.querySelectorAll(
            '.site-footer a[href="#"], .footer a[href="#"]'
        );

        Array.prototype.forEach.call(placeholderLinks, function (link) {
            link.addEventListener("click", function (event) {
                event.preventDefault();
                showComingSoon();
            });
        });
    }

    /* ---------------------------------------------------------
       Sticky header
       --------------------------------------------------------- */

    function initStickyHeader() {
        var header = document.getElementById("header");
        var lastScroll = -1;

        if (!header) {
            return;
        }

        function update() {
            var scrollTop = window.pageYOffset || document.documentElement.scrollTop;

            if (scrollTop === lastScroll) {
                return;
            }

            lastScroll = scrollTop;

            if (scrollTop > 8) {
                header.classList.add("is-stuck");
            } else {
                header.classList.remove("is-stuck");
            }
        }

        update();
        window.addEventListener("scroll", update, { passive: true });
    }

    /* ---------------------------------------------------------
       Mobile navigation
       --------------------------------------------------------- */

    function initMobileNav() {
        var toggle = document.getElementById("navToggle");
        var drawer = document.getElementById("mobileNav");
        var siteNav = document.getElementById("siteNav");

        if (!toggle || !drawer) {
            return;
        }

        function open() {
            drawer.hidden = false;
            // Force a reflow so the opening transition runs.
            void drawer.offsetWidth;
            drawer.classList.add("is-open");
            document.body.classList.add("nav-open");
            toggle.setAttribute("aria-expanded", "true");
            toggle.setAttribute("aria-label", "Close menu");
        }

        function close() {
            drawer.classList.remove("is-open");
            document.body.classList.remove("nav-open");
            toggle.setAttribute("aria-expanded", "false");
            toggle.setAttribute("aria-label", "Open menu");

            window.setTimeout(function () {
                if (!drawer.classList.contains("is-open")) {
                    drawer.hidden = true;
                }
            }, 240);
        }

        toggle.addEventListener("click", function () {
            if (drawer.classList.contains("is-open")) {
                close();
            } else {
                open();
            }
        });

        drawer.addEventListener("click", function (event) {
            var closer = event.target.closest("[data-nav-close]");

            if (closer || event.target === drawer) {
                close();
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && drawer.classList.contains("is-open")) {
                close();
                toggle.focus();
            }
        });

        if (siteNav) {
            siteNav.addEventListener("click", function (event) {
                if (event.target.closest("a")) {
                    close();
                }
            });
        }
    }

    /* ---------------------------------------------------------
       Password visibility toggle
       --------------------------------------------------------- */

    function initPasswordToggles() {
        var toggles = document.querySelectorAll(
            ".js-password-toggle[data-password-target]"
        );

        Array.prototype.forEach.call(toggles, function (toggle) {
            var field = document.getElementById(
                toggle.getAttribute("data-password-target")
            );

            if (!field) {
                return;
            }

            toggle.addEventListener("click", function () {
                var isVisible = field.type === "text";

                field.type = isVisible ? "password" : "text";
                toggle.setAttribute("aria-pressed", isVisible ? "false" : "true");
                toggle.setAttribute(
                    "aria-label",
                    isVisible ? "Show password" : "Hide password"
                );
            });
        });
    }

    /* ---------------------------------------------------------
       Boot
       --------------------------------------------------------- */

    function init() {
        initComingSoon();
        initStickyHeader();
        initMobileNav();
        initPasswordToggles();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
