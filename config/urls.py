"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static
# from config.views import home 

urlpatterns = [
    # Staff dashboard. Declared before the storefront include so
    # /dashboard/ is never swallowed by the catch-all storefront routes.
    path("dashboard/", include("apps.dashboard.urls")),
    path("checkout/", include("apps.orders.urls")),
    path("", include("apps.storefront.urls")),  # Include the storefront app urls
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),  # Include the auth urls
    path('customers/', include('apps.customers.urls')),  # Include the customers app urls
    path('cart/', include('apps.cart.urls')),  # Include the cart app urls
]


# Serve uploaded media files during local development.
if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )


handler404 = "apps.storefront.views.custom_404"
