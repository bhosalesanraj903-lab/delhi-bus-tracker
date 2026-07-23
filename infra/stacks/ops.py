"""Cost guardrails: $20 budget alarm + overnight scale-to-zero.

Delhi buses barely run 01:30-04:30 IST, so all three services scale to 0
tasks at 20:00 UTC (01:30 IST) and back to 1 at 23:00 UTC (04:30 IST).
"""
from aws_cdk import Stack
from aws_cdk import aws_applicationautoscaling as appscaling
from aws_cdk import aws_budgets as budgets
from constructs import Construct

from .compute import ComputeStack

BUDGET_USD = 20
ALERT_EMAIL = "sanrajsb111@gmail.com"


class OpsStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, *, compute: ComputeStack, **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        budgets.CfnBudget(
            self,
            "MonthlyBudget",
            budget=budgets.CfnBudget.BudgetDataProperty(
                budget_name="bustracker-monthly",
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=budgets.CfnBudget.SpendProperty(
                    amount=BUDGET_USD, unit="USD"
                ),
            ),
            notifications_with_subscribers=[
                budgets.CfnBudget.NotificationWithSubscribersProperty(
                    notification=budgets.CfnBudget.NotificationProperty(
                        notification_type="ACTUAL",
                        comparison_operator="GREATER_THAN",
                        threshold=pct,
                        threshold_type="PERCENTAGE",
                    ),
                    subscribers=[
                        budgets.CfnBudget.SubscriberProperty(
                            subscription_type="EMAIL", address=ALERT_EMAIL
                        )
                    ],
                )
                for pct in (50, 80, 100)
            ],
        )

        for name, service in compute.services.items():
            scaling = service.auto_scale_task_count(min_capacity=1, max_capacity=1)
            scaling.scale_on_schedule(
                "NightOff",
                schedule=appscaling.Schedule.cron(hour="20", minute="0"),
                min_capacity=0,
                max_capacity=0,
            )
            # Up only every 3rd day of the month (1,4,...,31): one Delhi
            # service day of collection per run. The daily NightOff above is
            # a no-op on days that are already at zero. Month rollover can
            # give one adjacent or skipped run (31st -> 1st) - acceptable.
            scaling.scale_on_schedule(
                "MorningOn",
                schedule=appscaling.Schedule.cron(day="1/3", hour="23", minute="0"),
                min_capacity=1,
                max_capacity=1,
            )
