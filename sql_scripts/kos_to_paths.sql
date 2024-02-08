CREATE TABLE IF NOT EXISTS "mgc_kegg_path_kos_temp" ("keggpathway_id" text NOT NULL, "keggko_id" text NOT NULL);

.separator |
.import pathway_names.bulk mgc_kegg_path_kos_temp

INSERT INTO mgc_kegg_path_kos(keggpathway_id, keggko_id) SELECT keggpathway_id, keggko_id FROM mgc_kegg_path_kos_temp;
DROP TABLE mgc_kegg_path_kos_temp
