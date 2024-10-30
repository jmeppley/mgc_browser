from django import forms
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit, Div


class ClusterRepFilterFormHelper(FormHelper):
    form_method = 'GET'
    layout = Layout(
        Submit('submit', 'Apply Filter'),
        Div(
            'egg_og__iexact',
            'egg_desc__icontains',
            'kegg_ko_set__ko__iexact',
            css_class='field_row',            
        ),
        Div(
            'tax_species__iexact',
            'tax_genus__iexact',
            'tax_family__iexact',
            'tax_order__iexact',
            'tax_class__iexact',
            'tax_phylum__iexact',
            'tax_domain__iexact',
            css_class='field_row',            
        ),
    )

class ContigForm(forms.Form):
    contig_ogs_filter = forms.CharField(
        label="Comma-sepearated list of OGs",
        max_length=256,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = 'contig_ogs_search'
        self.helper.form_class = 'table_form'
        self.helper.form_method = 'get'
        
        self.helper.add_input(Submit('submit', 'Submit'))
