from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit


class ClusterRepFilterFormHelper(FormHelper):
    form_method = 'GET'
    layout = Layout(
        'egg_og',
        Submit('submit', 'Apply Filter'),
    )

