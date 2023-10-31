# This is modified from an auto-generated Django model module.
from django.db import models


class ContigData(models.Model):
    contig = models.TextField(unique=True, blank=False, null=False, primary_key=True)
    length = models.IntegerField(blank=False, null=False)
    coverage = models.FloatField(blank=True, null=True)
    gc = models.FloatField(blank=False, null=False)
    cov_per_bil = models.FloatField(blank=True, null=True)
    gene_count = models.IntegerField(blank=True, null=True)

    class Meta:
        managed = True
        db_table = 'contig_data'


class GeneData(models.Model):
    gene = models.TextField(unique=True, blank=False, null=False, primary_key=True)
    gc = models.FloatField(blank=False, null=False)
    cluster_rep = models.TextField(blank=False, null=False)
    contig = models.TextField(blank=False, null=False)
    contig_start = models.IntegerField(blank=False, null=False)
    contig_end = models.IntegerField(blank=False, null=False)
    contig_frame = models.IntegerField(blank=False, null=False)

    class Meta:
        managed = True
        db_table = 'gene_data'


class GeneFamsEnCazy(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_CAZy'


class GeneFamsEnDescription(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_Description'


class GeneFamsEnEc(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_EC'


class GeneFamsEnGos(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_GOs'


class GeneFamsEnKeggPathway(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_KEGG_Pathway'


class GeneFamsEnKeggKo(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_KEGG_ko'


class GeneFamsEnPfams(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_PFAMs'


class GeneFamsEnRootOg(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_root_og'


class GeneFamsEnTaxOg(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_EN_tax_og'


class GeneFamsKegg(models.Model):
    gene = models.TextField(blank=False, null=False)  
    annot = models.TextField(blank=False, null=False)  

    class Meta:
        managed = False
        db_table = 'gene_fams_KEGG'


class TaxonAnnots(models.Model):
    gene = models.TextField(unique=True, blank=False, null=False)
    tax_species = models.TextField(blank=True, null=True)
    tax_genus = models.TextField(blank=True, null=True)
    tax_family = models.TextField(blank=True, null=True)
    tax_order = models.TextField(blank=True, null=True)
    tax_class = models.TextField(blank=True, null=True)
    tax_phylum = models.TextField(blank=True, null=True)
    tax_domain = models.TextField(blank=True, null=True)
    function = models.TextField(blank=True, null=True)
    min_pct_id = models.FloatField(db_column='min_pct_ID', blank=False, null=False)  # Field name made lowercase.
    hit_count = models.IntegerField(blank=False, null=False)
    top_hit = models.TextField(blank=False, null=False)
    top_pct_id = models.FloatField(db_column='top_pct_ID', blank=False, null=False)  # Field name made lowercase.
    top_score = models.FloatField(blank=False, null=False)
    top_desc = models.FloatField(blank=False, null=False)

    class Meta:
        managed = False
        db_table = 'taxon_annots'
