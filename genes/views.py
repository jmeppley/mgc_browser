from django.http import HttpResponseRedirect, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import generic

from .models import Gene, Contig, ClusterRep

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
