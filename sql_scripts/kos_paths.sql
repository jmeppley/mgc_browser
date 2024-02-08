DELETE from mgc_kegg_ko;

.separator |
.import ko_name_desc.bulk mgc_kegg_ko
.import pathway_names.bulk mgc_kegg_path
