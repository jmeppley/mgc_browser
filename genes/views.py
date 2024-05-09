from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from django_filters.views import FilterView
from django_tables2 import SingleTableMixin, SingleTableView
from django_tables2.export.views import ExportMixin

from .models import Gene, Contig, ClusterRep, KeggPathway, KeggKO
from .filters import ClusterRepFilter
from .tables import ClusterRepTable, ContigTable, GeneTable, RepGeneTable
from .forms import ClusterRepFilterFormHelper

class FilteredSingleTableView(SingleTableMixin, ExportMixin, FilterView):
    formhelper_class = None

    def get_filterset(self, filterset_class):
        kwargs = self.get_filterset_kwargs(filterset_class)
        filterset = filterset_class(**kwargs)
        filterset.form.helper = self.formhelper_class()
        return filterset

class ClusterRepsTable(FilteredSingleTableView):
    """ URL: /genes/reps/
    Displays table of cluser reps
    """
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

class KeggPathView(generic.DetailView):
    """ URL: /genes/gene/{pk}
    Let's link the genes in contigs to their cluster rep """
    model = KeggPathway
    template_name = "genes/ko_path.html"
    context_object_name = "path"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        item = context[self.context_object_name]
        gene_table = ClusterRepTable(item.cluster_reps)
        context['gene_table'] = gene_table
        kos = list(item.kos.all())
        context['kos'] = kos
        return context

class KeggKoView(generic.DetailView):
    """ URL: /genes/gene/{pk}
    Let's link the genes in contigs to their cluster rep """
    model = KeggKO
    template_name = "genes/ko.html"
    context_object_name = "ko"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        item = context[self.context_object_name]
        gene_table = ClusterRepTable(item.clusterrep_set.all())
        context['gene_table'] = gene_table
        paths = list(item.keggpathway_set.all())
        context['paths'] = paths
        return context

class ClusterRepView(ExportMixin, SingleTableMixin, generic.DetailView):
    """ URL: /genes/gene/{pk}
    Displays the annotations for a cluster rep
    and a table of genes in its cluster
    """
    
    # for the DetailView
    model = ClusterRep
    template_name = "genes/detail.html"
    context_object_name = "rep"
    
    # for the single table mixin
    table_class = RepGeneTable
    context_table_name = 'gene_table'

    def get_table_data(self):
        cluster_rep = self.get_object()
        return cluster_rep.gene_set.all()
    
    """
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cluster_rep = context['rep']
        table = RepGeneTable(cluster_rep.gene_set.all())
        context['gene_table'] = table
        return context
        """
    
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
