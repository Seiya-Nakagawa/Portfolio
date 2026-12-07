import json
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from portfolio.management.commands.import_skill_master import SEED_FILE
from portfolio.models import Skill, SkillCategory

MIGRATION = "portfolio.migrations.0027_kubernetes_resources_category"
CATEGORY = "Kubernetes リソース"


def _create_categories(*names: str) -> None:
    for position, name in enumerate(names, start=1):
        SkillCategory.objects.create(name=name, sort_order=position * 10)


def _category_order() -> list[str]:
    return list(
        SkillCategory.objects.order_by("sort_order").values_list("name", flat=True)
    )


def _seed_categories() -> list[dict]:
    return json.loads(SEED_FILE.read_text(encoding="utf-8"))["categories"]


class KubernetesResourcesMigrationTests(TestCase):
    def setUp(self):
        self.migration = import_module(MIGRATION)

    def test_Kubernetesの直後に種類を追加する(self):
        _create_categories("コンテナ", "Kubernetes", "CI/CD")

        self.migration.add_kubernetes_resources_category(apps, None)

        self.assertEqual(
            _category_order(), ["コンテナ", "Kubernetes", CATEGORY, "CI/CD"]
        )

    def test_種類が登録済みでも重複して作らず位置を直す(self):
        _create_categories("Kubernetes", "CI/CD", CATEGORY)

        self.migration.add_kubernetes_resources_category(apps, None)

        self.assertEqual(_category_order(), ["Kubernetes", CATEGORY, "CI/CD"])

    def test_Kubernetesがなければ何もしない(self):
        _create_categories("言語")

        self.migration.add_kubernetes_resources_category(apps, None)

        self.assertEqual(_category_order(), ["言語"])

    def test_種データの取り込み後もKubernetesの直後に並ぶ(self):
        _create_categories("コンテナ", "Kubernetes", "CI/CD")
        self.migration.add_kubernetes_resources_category(apps, None)

        call_command("import_skill_master", stdout=StringIO())

        order = _category_order()
        self.assertEqual(order.index(CATEGORY), order.index("Kubernetes") + 1)
        deployment = Skill.objects.get(category=CATEGORY, name="Deployment")
        self.assertEqual(deployment.skill_id, "k8s-deployment")
        self.assertEqual(deployment.subcategory, "Workload Resources")
        self.assertTrue(deployment.is_master)


class KubernetesResourcesSeedTests(SimpleTestCase):
    def test_種データはKubernetesの直後にリソースの種類を登録する(self):
        categories = _seed_categories()
        order = [c["name"] for c in categories]
        entry = next(c for c in categories if c["name"] == CATEGORY)
        names = [s["name"] for s in entry["skills"]]

        self.assertEqual(order.index(CATEGORY), order.index("Kubernetes") + 1)
        self.assertEqual(entry["skill_id_prefix"], "k8s-")
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(s.get("subcategory") for s in entry["skills"]))
        for kind in ("Pod", "Deployment", "Service", "Ingress", "ConfigMap"):
            self.assertIn(kind, names)
