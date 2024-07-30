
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
