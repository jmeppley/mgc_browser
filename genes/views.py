from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from django_filters.views import FilterView
from django_tables2 import SingleTableMixin, SingleTableView

from .models import Gene, Contig, ClusterRep
from .filters import ClusterRepFilter
from .tables import ClusterRepTable, ContigTable, GeneTable, RepGeneTable
from .forms import ClusterRepFilterFormHelper

class FilteredSingleTableView(SingleTableMixin, FilterView):
    formhelper_class = None

    def get_filterset(self, filterset_class):
        kwargs = self.get_filterset_kwargs(filterset_class)
        filterset = filterset_class(**kwargs)
        filterset.form.helper = self.formhelper_class()
        return filterset

class ClusterRepView(FilteredSingleTableView):
    " URL: /genes/reps/"
    template_name = 'genes/cluster_rep.html'
    table_class = ClusterRepTable
    paginate_by = 25
    filterset_class = ClusterRepFilter
    formhelper_class = ClusterRepFilterFormHelper

class ContigsView(SingleTableView):
    """ URL: /genes/contigs/
    Now using django-tables2 """
    template_name = "contigs/index.html"
    paginate_by = 25
    table_class = ContigTable
    model = Contig

def debug(request):
    breakpoint()
    return HttpResponse("Done debugging")

class DetailView(generic.DetailView):
    """ URL: /genes/gene/{pk}
    Let's link the genes in contigs to their cluster rep """
    model = ClusterRep
    template_name = "genes/detail.html"
    context_object_name = "rep"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cluster_rep = context['rep']
        table = RepGeneTable(cluster_rep.gene_set.all())
        context['gene_table'] = table
        return context

class ContigView(generic.DetailView):
    " URL: /genes/contig/{pk} "
    model = Contig
    template_name = "contigs/detail.html"
    context_object_name = "contig"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contig = context['contig']
        table = GeneTable(contig.gene_set.all())
        context['gene_table'] = table
        return context
