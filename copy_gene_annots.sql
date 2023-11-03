BEGIN;
INSERT INTO mgc_cluster_rep (rep) SELECT DISTINCT cluster_rep_id FROM mgc_gene;
UPDATE mgc_cluster_rep SET kegg_ko_id = (SELECT annot from gene_fams_KEGG where gene_fams_KEGG.gene = mgc_cluster_rep.rep);
UPDATE mgc_cluster_rep SET egg_desc = (SELECT annot from gene_fams_EN_Description where gene_fams_EN_Description.gene = mgc_cluster_rep.rep);
UPDATE mgc_cluster_rep SET egg_og = (SELECT annot from gene_fams_EN_root_og where gene_fams_EN_root_og.gene = mgc_cluster_rep.rep);
COMMIT;
