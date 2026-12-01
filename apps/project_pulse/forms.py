"""Explicit project-scoped operational forms (never accept client company IDs)."""
from decimal import Decimal

from django import forms
from django.db import models

from .models import PulseTask, PulseWorkCategory, PulseProjectTeamMember


class PulseCategoryForm(forms.ModelForm):
    class Meta:
        model = PulseWorkCategory
        fields = ("name", "section")
        labels = {"name": "Work Category Name"}


class PulseTaskForm(forms.ModelForm):
    """Project works are execution activities, not personal assignments."""
    class Meta:
        model = PulseTask
        fields = ("category", "serial_number", "title", "unit", "quantity", "description", "issues", "remarks", "planned_start", "due_date", "sort_order")
        labels = {
            "category": "Work category", "serial_number": "SN", "title": "Work", "unit": "Unit", "quantity": "Quantity",
            "planned_start": "Planned start", "due_date": "Target completion",
            "sort_order": "Display order",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "issues": forms.Textarea(attrs={"rows": 2}),
            "remarks": forms.Textarea(attrs={"rows": 2}),
            "planned_start": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "due_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "sort_order": forms.NumberInput(attrs={"min": 0}),
            "quantity": forms.NumberInput(attrs={"step": "0.0001", "min": "0"}),
        }

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = PulseWorkCategory.objects.filter(
            project=project, archived_at__isnull=True
        )
        self.fields["category"].empty_label = "Choose work category"
        if self.instance.pk and self.instance.tracking_method == "quantity":
            self.fields["quantity"].disabled = True
            self.fields["quantity"].help_text = "Change the planned quantity through Update Progress (work management authority required)."



class PulseProgressForm(forms.Form):
    progress_percent = forms.DecimalField(required=False, max_digits=5, decimal_places=2,
        label="Percentage of completion", min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01", "inputmode": "decimal"}),
        help_text="Use 0–100 with up to two decimal places in percentage mode.",
    )
    tracking_method = forms.ChoiceField(required=False, choices=[("percentage", "Percentage"), ("quantity", "Quantity")])
    planned_quantity = forms.DecimalField(required=False, min_value=0, max_digits=18, decimal_places=4, help_text="Optional new planned quantity; blank preserves the existing plan. Work management authority required to change it.")
    completed_quantity = forms.DecimalField(required=False, min_value=0, max_digits=18, decimal_places=4, help_text="Quantity mode uses the planned quantity on the work. Without a positive plan, completion is unknown.")
    status = forms.ChoiceField(
        label="Work status", required=False,
        choices=[("auto", "Automatic (based on percentage)")] + list(PulseTask.Status.choices),
        initial="auto",
        help_text="Automatic: 0% Not started, partial completion In progress, 100% Completed. Blocked, On hold and Cancelled preserve partial progress.",
    )
    note = forms.CharField(
        required=False, max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Work completed, evidence or reason for delay"}),
    )


    def clean(self):
        data = super().clean()
        if data.get("tracking_method") == "quantity":
            if data.get("completed_quantity") is None:
                self.add_error("completed_quantity", "Enter completed quantity.")
        elif data.get("progress_percent") is None:
            self.add_error("progress_percent", "Enter completion percentage.")
        return data



from .models import PulseExpenseCategory, PulseExpenseEntry


class PulseExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = PulseExpenseCategory
        fields = ("name", "description", "sort_order")
        widgets = {"description": forms.Textarea(attrs={"rows": 2}),
                   "sort_order": forms.NumberInput(attrs={"min": 0})}


from .models import PulseCostCommitment


class PulseExpenseForm(forms.ModelForm):
    commitment = forms.ModelChoiceField(queryset=PulseCostCommitment.objects.none(), required=False, help_text="Optional: match the same work category or overhead allocation.")
    work_category = forms.ModelChoiceField(queryset=PulseWorkCategory.objects.none(), required=False, label="Allocate to work category (optional)", help_text="Leave blank for project overhead.")

    class Meta:
        model = PulseExpenseEntry
        fields = ("expense_category", "description", "amount", "expense_date",
                  "supplier_name", "reference", "notes")
        widgets = {"expense_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
                   "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, project, task=None, allow_commitments=False, **kwargs):
        super().__init__(*args, **kwargs)
        if allow_commitments:
            self.fields["commitment"].queryset = PulseCostCommitment.objects.filter(project=project).filter(models.Q(closed_at__isnull=True) | models.Q(pk=self.instance.commitment_id))
            self.initial["commitment"] = self.instance.commitment_id
        else:
            self.fields.pop("commitment")
        if task:
            self.fields.pop("work_category")
        else:
            self.fields["work_category"].queryset = PulseWorkCategory.objects.filter(project=project, archived_at__isnull=True)
            self.initial["work_category"] = self.instance.work_category_id
        query = PulseExpenseCategory.objects.filter(project=project, archived_at__isnull=True)
        if self.instance.pk:
            query = PulseExpenseCategory.objects.filter(project=project).filter(
                models.Q(archived_at__isnull=True) | models.Q(pk=self.instance.expense_category_id)
            )
        self.fields["expense_category"].queryset = query.order_by("sort_order", "name")
        self.fields["expense_category"].empty_label = "Choose an expense category"


from .models import PulseExpensePayment


class PulseExpensePaymentForm(forms.ModelForm):
    class Meta:
        model = PulseExpensePayment
        fields = ("amount", "paid_on", "method", "reference", "remarks")
        widgets = {
            "amount": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "paid_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "remarks": forms.Textarea(attrs={"rows": 2}),
        }


class PulseBudgetProposalForm(forms.Form):
    amount = forms.DecimalField(
        label="Proposed budget (SAR)", max_digits=14, decimal_places=2,
        min_value=Decimal("0.00"), max_value=Decimal("999999999999.99"),
        widget=forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
        help_text="Entire approved category cost allowance, not an increment or expense.",
    )
    reason = forms.CharField(
        label="Reason / basis", max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Required for the initial budget and every revision.",
    )


class PulseContractForm(forms.Form):
    amount = forms.DecimalField(label="Complete base contract value (SAR)", max_digits=14, decimal_places=2,
        min_value=Decimal("0.00"), widget=forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
        help_text="Entire revised base contract, not an additional payment or variation.")
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))


class PulseVariationForm(forms.Form):
    description = forms.CharField(max_length=220)
    reference = forms.CharField(max_length=100, required=False)
    amount = forms.DecimalField(label="Change in contract value (SAR)", max_digits=14, decimal_places=2,
        widget=forms.NumberInput(attrs={"step": "0.01"}),
        help_text="Use negative amounts for deductions / omissions.")
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))

    def clean_amount(self):
        value = self.cleaned_data["amount"]
        if value == 0:
            raise forms.ValidationError("Variation cannot be zero.")
        return value


class PulseForecastForm(forms.Form):
    remaining_cost = forms.DecimalField(label="Estimated remaining cost (SAR)", max_digits=14, decimal_places=2,
        min_value=Decimal("0.00"), widget=forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
        help_text="Only costs still expected to be incurred. Already-approved expenses are added automatically.")
    as_of_date = forms.DateField(label="Estimate as of", widget=forms.DateInput(attrs={"type":"date"}, format="%Y-%m-%d"))
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))
