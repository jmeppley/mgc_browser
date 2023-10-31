from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from .models import GeneData

class IndexView(generic.ListView):
    " ListView has built in pagination"
    paginate_by = 10
    model = GeneData
    template_name = "genes/index.html"
    #context_object_name = "first_ten_genes"

class DetailView(generic.DetailView):
    model = GeneData
    template_name = "genes/detail.html"
    context_object_name = "genedata"
