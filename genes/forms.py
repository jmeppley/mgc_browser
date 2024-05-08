from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit, Div


class ClusterRepFilterFormHelper(FormHelper):
    form_method = 'GET'
    layout = Layout(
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
        Submit('submit', 'Apply Filter'),
    )

