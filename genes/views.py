from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from .models import Gene, Contig

def debug(request):
    breakpoint()
    return HttpResponse("Done debugging")

class IndexView(generic.ListView):
    " ListView has built in pagination"
    paginate_by = 10
    model = Gene
    template_name = "genes/index.html"
    #context_object_name = "first_ten_genes"

class DetailView(generic.DetailView):
    model = Gene
    template_name = "genes/detail.html"
    context_object_name = "gene"
    
class ContigsView(generic.ListView):
    " ListView has built in pagination"
    paginate_by = 10
    model = Contig
    template_name = "contigs/index.html"

class ContigView(generic.DetailView):
    model = Contig
    template_name = "contigs/detail.html"
    context_object_name = "contig"
