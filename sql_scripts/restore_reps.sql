
INSERT INTO "mgc_cluster_rep" (
        "rep", "egg_og", "egg_desc", "tax_class", "tax_domain", "tax_family", "tax_genus", "tax_hit_score", "tax_order", "tax_phylum", "tax_species"
    )
    SELECT "rep", "egg_og", "egg_desc", "tax_class", "tax_domain", "tax_family", "tax_genus", "tax_hit_score", "tax_order", "tax_phylum", "tax_species"
    FROM "mgc_cluster_rep_temp";
