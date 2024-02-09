from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit


class ClusterRepFilterFormHelper(FormHelper):
    form_method = 'GET'
    layout = Layout(
        'egg_og__iexact',
        'egg_desc__icontains',
        'kegg_ko_set__ko__iexact',
        Submit('submit', 'Apply Filter'),
    )
    #'kegg_kos',

