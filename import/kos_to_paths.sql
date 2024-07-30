CREATE TABLE IF NOT EXISTS "mgc_kegg_path_kos_temp" ("keggpathway_id" text NOT NULL, "keggko_id" text NOT NULL);
DELETE FROM mgc_kegg_path_kos_temp;
DELETE FROM mgc_kegg_path_kos;

.separator |
.import sql_scripts/ko_pathway.bulk mgc_kegg_path_kos_temp

INSERT INTO mgc_kegg_path_kos(keggpathway_id, keggko_id) SELECT keggpathway_id, keggko_id FROM mgc_kegg_path_kos_temp;
DROP TABLE mgc_kegg_path_kos_temp
