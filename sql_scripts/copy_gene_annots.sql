BEGIN;
INSERT INTO mgc_cluster_rep (rep) SELECT DISTINCT cluster_rep_id FROM mgc_gene;
UPDATE mgc_cluster_rep SET egg_desc = (SELECT annot from gene_fams_EN_Description where gene_fams_EN_Description.gene = mgc_cluster_rep.gene);
UPDATE mgc_gene SET egg_og = (SELECT annot from gene_fams_EN_root_og where gene_fams_EN_root_og.gene = mgc_gene.gene);

INSERT INTO mgc_cluster_rep_kegg_ko (clusterrep_id, keggko_id) WITH RECURSIVE split(rep, ko, str) AS (
    SELECT gene, '', annot||';' FROM gene_fams_KEGG
    UNION ALL SELECT
    rep,
    substr(str, 0, instr(str, ';')),
    substr(str, instr(str, ';')+1)
    FROM split WHERE str!=''
)
SELECT rep, ko
FROM split
WHERE ko!='';

INSERT INTO mgc_kegg_ko (ko) SELECT DISTINCT keggko_id FROM mgc_cluster_rep_kegg_ko;
COMMIT;
