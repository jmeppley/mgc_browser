"""Views for the MGC gene-cluster explorer.

Pages read the scientific data through genes/duck.py. Pages that still need
porting from the old ORM version render a placeholder (see NotPortedView), so
that their URLs and the links to them keep working in the meantime.
"""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render
from django.views import View


@login_not_required
def about(request):
    """Landing page with links to the main pages."""
    return render(request, "genes/about.html")


class NotPortedView(View):
    """Placeholder for a page that hasn't been ported to DuckDB yet."""

    page = ""

    def get(self, request, *args, **kwargs):
        return render(request, "genes/not_ported.html",
                      {"page": self.page, "args": kwargs}, status=501)


def not_ported(page: str):
    return NotPortedView.as_view(page=page)
