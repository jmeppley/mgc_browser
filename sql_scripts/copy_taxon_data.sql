BEGIN;

UPDATE mgc_cluster_rep SET tax_species =
    (SELECT tax_species from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_genus =
    (SELECT tax_genus from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_family =
    (SELECT tax_family from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_order =
    (SELECT tax_order from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_class =
    (SELECT tax_class from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_phylum =
    (SELECT tax_phylum from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_domain =
    (SELECT tax_domain from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

UPDATE mgc_cluster_rep SET tax_hit_score =
    (SELECT top_pct_ID from taxon_annots where taxon_annots.gene = mgc_cluster_rep.rep);

DROP TABLE taxon_annots;

COMMIT;
