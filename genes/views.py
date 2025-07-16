from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic
from django.template import loader as template_loader

from django_filters.views import FilterView
from django_tables2 import SingleTableMixin, SingleTableView
from django_tables2.export.views import ExportMixin
from django.views.generic.edit import FormMixin

from django.contrib.auth.decorators import login_not_required

from .models import Gene, Contig, ClusterRep, KeggPathway, KeggKO, Sample
from .filters import ClusterRepFilter
from .tables import ClusterRepTable, ContigTable, GeneTable, RepGeneTable, \
                    SampleRepsAbundTable, SampleTable
from .forms import ClusterRepFilterFormHelper, ContigForm
from .strings import CATALOG_VERSION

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

class AbundancesTable(FilterView):
    filterset_class = ClusterRepFilter
    formhelper_class = ClusterRepFilterFormHelper

    def render_to_response(self, context, **kwargs):
        return self.export_abundance_csv(context['object_list'])

    def export_abundance_csv(self, reps_list):
        """ This might overwhelm the RAM. If it does we'll need another
        approach """
        abundances = self.get_abundance_dataset(reps_list)
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        filename = f"aloha.{CATALOG_VERSION}.abundances.csv"
        response["Content-Disposition"] = \
                    f'attachment; filename="{filename}"'
        response.write(abundances.export("csv"))
        return response

    def get_abundance_dataset(self, reps_list):
        # make an abundance dataset
        from tablib import Dataset
        dataset = Dataset(title=f"ALOHA {CATALOG_VERSION} cluster query abundances")
        dataset.headers = ["Sample", "Cluster", "Abundance"]
        
        # self.get_table_data returns list of CLusterRep objects
        print("n reps:", len(reps_list))
        print("type reps:", type(reps_list))
        for rep in reps_list:
            #print('rep:', rep)
            for abundance in rep.abundance_set.all():
                dataset.append([
                    abundance.sample.sample,
                    rep.rep,
                    str(abundance.abundance)
                ])
        return dataset


def _get_contig_sql(filter_str):
    """
    For now we are expecting a comma separated list of OGs
    """

    print("FitlerString: " + filter_str)

    og_contigs_template = """ contig IN (
        SELECT contig
        FROM mgc_cluster_rep
        LEFT JOIN mgc_gene ON mgc_cluster_rep.id = cluster_rep_id
        LEFT JOIN mgc_contig ON mgc_contig.id = contig_id
        WHERE egg_og = '{og}'
        )"""

    where_clause = " AND ".join(
        og_contigs_template.format(og=og)
        for og in filter_str.split(',')
    )

    sql = "SELECT * FROM mgc_contig WHERE " + where_clause
    print("SQL: " + sql)
    return sql

class SamplesView(ExportMixin, SingleTableView):
    """ URL: /genes/samples/
    """
    template_name = "contigs/samples.html"
    paginate_by = 15
    table_class = SampleTable
    model = Sample

class ContigsView(SingleTableView, FormMixin):
    """ URL: /genes/contigs/
    Now using django-tables2 """
    template_name = "contigs/index.html"
    paginate_by = 25
    table_class = ContigTable
    model = Contig
    form_class = ContigForm

    def get_table_data(self):
        obj_mngr = Contig.objects
        query = self.request.GET.get('contig_ogs_filter')
        if query:
            return obj_mngr.raw(
                _get_contig_sql(query)
            )
        else:
            return obj_mngr.all()

@login_not_required
def about(request):
    template = template_loader.get_template('genes/about.html')
    context = {}
    return HttpResponse(template.render(context, request))

@login_not_required
def debug(request):
    breakpoint()
    return HttpResponse("Done debugging")

class KeggPathView(ExportMixin, SingleTableMixin, generic.DetailView):
    """ URL: /genes/gene/{pk}
    Let's link the genes in contigs to their cluster rep """
    
    # For the detail view
    model = KeggPathway
    template_name = "genes/ko_path.html"
    context_object_name = "path"
    
    # for the singletablemixin
    table_class = ClusterRepTable
    context_table_name = 'gene_table'
    def get_table_data(self):
        return self.get_object().cluster_reps

    # make the list of KOs available, too
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        item = context[self.context_object_name]
        context['kos'] = list(item.kos.all())
        return context

class KeggKoView(ExportMixin, SingleTableMixin, generic.DetailView):
    """ URL: /genes/gene/{pk}
    Let's link the genes in contigs to their cluster rep """
    # For the detail view
    model = KeggKO
    template_name = "genes/ko.html"
    context_object_name = "ko"
    
    # for the singletablemixin
    table_class = ClusterRepTable
    context_table_name = 'gene_table'
    def get_table_data(self):
        return self.get_object().clusterrep_set.all()

    # make the list of pathways available, too
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        item = context[self.context_object_name]
        context['paths'] = list(item.keggpathway_set.all())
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

    # override get_object to allow passing the rep name
    def get_object(self, queryset=None):
        # Access the pk from the URL keywords (self.kwargs)
        passed_pk = self.kwargs.get('pk').strip()
        if passed_pk.isdigit():
            # just return the keyed object by calling the parent versio of
            # get_object()
            return super().get_object(queryset)


        # they passed something other than a numeric key
        # try to look up by name
        return self.model.objects.get(rep=passed_pk)

    
    # for the single table mixin
    table_class = RepGeneTable
    context_table_name = 'gene_table'
    def get_table_data(self):
        cluster_rep = self.get_object()
        return cluster_rep.gene_set.all()
    
class ContigView(ExportMixin, SingleTableMixin, generic.DetailView):
    " URL: /genes/contig/{pk} "
    # for the detail view
    model = Contig
    template_name = "contigs/detail.html"
    context_object_name = "contig"

    # override get_object to allow passing the contig name
    def get_object(self, queryset=None):
        # Access the pk from the URL keywords (self.kwargs)
        passed_pk = self.kwargs.get('pk').strip()
        if passed_pk.isdigit():
            # just return the keyed object by calling the parent versio of
            # get_object()
            return super().get_object(queryset)

        # they passed something other than a numeric key
        # try to look up by name
        return self.model.objects.get(contig=passed_pk)

    # for the single table mixin
    table_class = GeneTable
    context_table_name = 'gene_table'
    def get_table_data(self):
        return self.get_object().gene_set.all()

class SampleView(SingleTableMixin, generic.DetailView):
    """ URL: /genes/sample/{pk}
    Displays a sample
    """
    # for the DetailView
    model = Sample
    template_name = "contigs/sample.html"
    context_object_name = "sample"

    # for the single table mixin
    table_class = SampleRepsAbundTable
    context_table_name = 'abund_table'
    def get_table_data(self):
        #top_ten = list(
        #    self.get_object().abundance_set.order_by('-abundance').all()[:10]
        #)
        return self.get_object().abundance_set.order_by('-abundance')
