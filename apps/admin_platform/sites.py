from django.contrib import admin, messages


class NeatAdminSite(admin.AdminSite):
    site_header = "NEAT DESIGNS"
    site_title = "Neat Designs Management"
    index_title = "Management overview"
    index_template = "admin/index.html"
    login_template = "admin/login.html"

    def index(self, request, extra_context=None):
        from .dashboard import DASHBOARD_RANGES, build_dashboard_context

        selected_range = request.GET.get("range", "30d")
        if selected_range not in DASHBOARD_RANGES:
            messages.warning(
                request,
                "The selected dashboard date range is invalid. "
                "Showing the last 30 days.",
            )
            selected_range = "30d"

        context = dict(extra_context or {})
        context.update(build_dashboard_context(request.user, selected_range))
        return super().index(request, context)
