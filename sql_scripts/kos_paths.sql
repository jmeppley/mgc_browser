DELETE from mgc_kegg_ko;

.separator |
.import sql_scripts/ko_name_desc.bulk mgc_kegg_ko
.import sql_scripts/pathway_names.bulk mgc_kegg_path
