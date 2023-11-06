from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from django_filters.views import FilterView
from django_tables2 import SingleTableMixin

from .models import Gene, Contig, ClusterRep
from .filters import ClusterRepFilter
from .tables import ClusterRepTable
from .forms import ClusterRepFilterFormHelper

class FilteredSingleTableView(SingleTableMixin, FilterView):
    formhelper_class = None

    def get_filterset(self, filterset_class):
        kwargs = self.get_filterset_kwargs(filterset_class)
        filterset = filterset_class(**kwargs)
        filterset.form.helper = self.formhelper_class()
        return filterset

class ClusterRepView(FilteredSingleTableView):
    template_name = 'genes/cluster_rep.html'
    table_class = ClusterRepTable
    paginate_by = 25
    filterset_class = ClusterRepFilter
    formhelper_class = ClusterRepFilterFormHelper

def debug(request):
    breakpoint()
    return HttpResponse("Done debugging")

class IndexView(generic.ListView):
    " ListView has built in pagination"
    paginate_by = 10
    model = ClusterRep
    template_name = "genes/index.html"

class DetailView(generic.DetailView):
    """ Let's link the genes in contigs to their cluster rep """
    model = ClusterRep
    template_name = "genes/detail.html"
    context_object_name = "rep"
    
class ContigsView(generic.ListView):
    " ListView has built in pagination"
    paginate_by = 10
    model = Contig
    template_name = "contigs/index.html"

class ContigView(generic.DetailView):
    model = Contig
    template_name = "contigs/detail.html"
    context_object_name = "contig"
