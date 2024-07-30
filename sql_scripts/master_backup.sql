CREATE TABLE IF NOT EXISTS "mgc_contig_temp" (
    "contig" text NOT NULL PRIMARY KEY, 
    "length" integer NOT NULL, 
    "coverage" real NULL, 
    "gc" real NOT NULL,
    "cov_per_bil" real NULL, 
    "gene_count" integer NULL
);


INSERT INTO "mgc_contig_temp" ("contig", "length", "coverage", "gc", "cov_per_bil", "gene_count") 
     SELECT "contig", "length", "coverage", "gc", "cov_per_bil", "gene_count"
     FROM "mgc_contig";

DELETE FROM mgc_contig;
CREATE TABLE IF NOT EXISTS "mgc_gene_temp" (
    "gene" text NOT NULL PRIMARY KEY, 
    "gc" real NOT NULL, 
    "contig_start" integer NOT NULL,
    "contig_end" integer NOT NULL,
    "contig_frame" integer NOT NULL,
    "cluster_rep_id" text NOT NULL,
    "contig_id" text NOT NULL
);


INSERT INTO "mgc_gene_temp" ("gene", "gc", "cluster_rep_id", "contig_start", "contig_end", "contig_frame", "contig_id") 
     SELECT "gene", "gc", "cluster_rep_id", "contig_start", "contig_end", "contig_frame", "contig_id"
     FROM "mgc_gene";

DELETE FROM mgc_gene;
CREATE TABLE IF NOT EXISTS "mgc_kegg_ko_temp" (
   "ko" text NOT NULL PRIMARY KEY, "desc" text NULL, "name" text NULL
);


INSERT INTO "mgc_kegg_ko_temp" (
    "ko", "desc", "name" 
    ) 
     SELECT "ko", "desc", "name"
     FROM "mgc_kegg_ko";

DELETE FROM mgc_kegg_ko;

CREATE TABLE IF NOT EXISTS "mgc_kegg_path_temp" (
    "path" text NOT NULL PRIMARY KEY, "desc" text NOT NULL
);

INSERT INTO "mgc_kegg_path_temp" (
    "path", "desc"
    ) 
     SELECT "path", "desc"
     FROM "mgc_kegg_path";

DELETE FROM mgc_kegg_path;

CREATE TABLE IF NOT EXISTS "mgc_kegg_path_kos_temp" (
    "keggpathway_id" text NOT NULL,
    "keggko_id" text NOT NULL
);

INSERT INTO "mgc_kegg_path_kos_temp" (
    "keggpathway_id", "keggko_id"
    ) 
     SELECT "keggpathway_id", "keggko_id"
     FROM "mgc_kegg_path_kos";

DELETE FROM mgc_kegg_path_kos;

CREATE TABLE IF NOT EXISTS "mgc_cluster_rep_kegg_ko_set_temp" (
    "clusterrep_id" text NOT NULL,
    "keggko_id" text NOT NULL
);

INSERT INTO "mgc_cluster_rep_kegg_ko_set_temp" ("clusterrep_id", "keggko_id")
    SELECT "clusterrep_id", "keggko_id"
    FROM "mgc_cluster_rep_kegg_ko_set";

DELETE FROM mgc_cluster_rep_kegg_ko_set;

CREATE TABLE IF NOT EXISTS "mgc_cluster_rep_temp" (
    "rep" text NOT NULL PRIMARY KEY, 
    "egg_og" text NULL, 
    "egg_desc" text NULL, 
    "tax_class" text NULL, 
    "tax_domain" text NULL,
    "tax_family" text NULL, 
    "tax_genus" text NULL, 
    "tax_hit_score" real NULL, 
    "tax_order" text NULL,
    "tax_phylum" text NULL,
    "tax_species" text NULL
);

INSERT INTO "mgc_cluster_rep_temp" (
        "rep", "egg_og", "egg_desc", "tax_class", "tax_domain", "tax_family", "tax_genus", "tax_hit_score", "tax_order", "tax_phylum", "tax_species"
    )
    SELECT "rep", "egg_og", "egg_desc", "tax_class", "tax_domain", "tax_family", "tax_genus", "tax_hit_score", "tax_order", "tax_phylum", "tax_species"
    FROM "mgc_cluster_rep";

DELETE FROM mgc_cluster_rep;
