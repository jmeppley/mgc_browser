from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit


class ClusterRepFilterFormHelper(FormHelper):
    form_method = 'GET'
    layout = Layout(
        'kegg_ko_set__ko__iexact',
        'egg_og__iexact',
        'egg_desc__icontains',
        Submit('submit', 'Apply Filter'),
    )
    #'kegg_kos',

