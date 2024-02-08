CREATE TABLE IF NOT EXISTS "mgc_kegg_path_kos" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "keggpathway_id" text NOT NULL REFERENCES "mgc_kegg_path" ("path") DEFERRABLE INITIALLY DEFERRED, "keggko_id" text NOT NULL REFERENCES "mgc_kegg_ko" ("ko") DEFERRABLE INITIALLY DEFERRED);
CREATE UNIQUE INDEX "mgc_kegg_path_kos_keggpathway_id_keggko_id_171e275c_uniq" ON "mgc_kegg_path_kos" ("keggpathway_id", "keggko_id");
CREATE INDEX "mgc_kegg_path_kos_keggpathway_id_6eb07996" ON "mgc_kegg_path_kos" ("keggpathway_id");
CREATE INDEX "mgc_kegg_path_kos_keggko_id_e3c38f9e" ON "mgc_kegg_path_kos" ("keggko_id");
