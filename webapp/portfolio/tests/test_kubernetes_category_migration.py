import json
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from portfolio.management.commands.import_skill_master import SEED_FILE
from portfolio.models import Project, ProjectSkill, Skill, SkillCategory

MIGRATION = "portfolio.migrations.0026_kubernetes_category"


def _create_categories(*names: str) -> None:
    for position, name in enumerate(names, start=1):
        SkillCategory.objects.create(name=name, sort_order=position * 10)


def _create_skill(skill_id: str, category: str, name: str, **fields) -> Skill:
    return Skill.objects.create(
        skill_id=skill_id, category=category, name=name, sort_order=0, **fields
    )


def _category_order() -> list[str]:
    return list(
        SkillCategory.objects.order_by("sort_order").values_list("name", flat=True)
    )


class KubernetesCategoryMigrationTests(TestCase):
    def setUp(self):
        Skill.objects.all().delete()
        SkillCategory.objects.all().delete()
        self.migration = import_module(MIGRATION)

    def test_Kubernetes関連の項目を新しい種類へ移しコンテナの直後に並べる(self):
        _create_categories("IaC", "コンテナ", "CI/CD")
        _create_skill("terraform", "IaC", "Terraform")
        _create_skill("helm", "IaC", "Helm")
        _create_skill("docker", "コンテナ", "Docker")
        _create_skill("kubernetes", "コンテナ", "Kubernetes")
        _create_skill("jenkins", "CI/CD", "Jenkins")

        self.migration.add_kubernetes_category(apps, None)

        self.assertEqual(
            list(
                Skill.objects.order_by("sort_order").values_list("skill_id", "category")
            ),
            [
                ("terraform", "IaC"),
                ("docker", "コンテナ"),
                ("helm", "Kubernetes"),
                ("kubernetes", "Kubernetes"),
                ("jenkins", "CI/CD"),
            ],
        )
        self.assertEqual(_category_order(), ["IaC", "コンテナ", "Kubernetes", "CI/CD"])

    def test_対象外の種類にある同名の項目は移さない(self):
        _create_categories("コンテナ", "ツール")
        _create_skill("lens", "ツール", "Lens")

        self.migration.add_kubernetes_category(apps, None)

        self.assertEqual(Skill.objects.get(skill_id="lens").category, "ツール")

    def test_独自スキル項目も同じ名前なら移す(self):
        user = get_user_model().objects.create(username="someone")
        _create_categories("コンテナ")
        _create_skill("custom-helm", "コンテナ", "helm", owner=user)
        _create_skill("custom-other", "コンテナ", "社内基盤", owner=user)

        self.migration.add_kubernetes_category(apps, None)

        self.assertEqual(
            Skill.objects.get(skill_id="custom-helm").category, "Kubernetes"
        )
        self.assertEqual(
            Skill.objects.get(skill_id="custom-other").category, "コンテナ"
        )

    def test_移動後に共通マスタと同名になる独自スキル項目は使用実績を付け替えて統合する(
        self,
    ):
        user = get_user_model().objects.create(username="someone")
        _create_categories("IaC", "コンテナ")
        master = _create_skill("helm", "IaC", "Helm")
        custom = _create_skill("custom-helm", "コンテナ", "helm", owner=user)
        only_custom = Project.objects.create(
            owner=user, name="独自のみ", start_year_month="2026-01"
        )
        both = Project.objects.create(
            owner=user, name="両方", start_year_month="2026-02"
        )
        ProjectSkill.objects.create(project=only_custom, skill=custom, version="3")
        ProjectSkill.objects.create(project=both, skill=custom, version="2")
        ProjectSkill.objects.create(project=both, skill=master, version="3")

        self.migration.add_kubernetes_category(apps, None)

        self.assertFalse(Skill.objects.filter(skill_id="custom-helm").exists())
        self.assertEqual(
            sorted(
                ProjectSkill.objects.values_list("project__name", "skill_id", "version")
            ),
            [("両方", "helm", "3"), ("独自のみ", "helm", "3")],
        )

    def test_種類が登録済みでも重複して作らない(self):
        _create_categories("コンテナ", "CI/CD", "Kubernetes")
        _create_skill("k3s", "コンテナ", "k3s")

        self.migration.add_kubernetes_category(apps, None)

        self.assertEqual(_category_order(), ["コンテナ", "Kubernetes", "CI/CD"])
        self.assertEqual(Skill.objects.get(skill_id="k3s").category, "Kubernetes")

    def test_移動元の種類がなければ何もしない(self):
        _create_categories("言語")

        self.migration.add_kubernetes_category(apps, None)

        self.assertEqual(_category_order(), ["言語"])


class KubernetesSeedTests(SimpleTestCase):
    def test_移動する項目は種データでもKubernetesにのみ登録する(self):
        # 種データが移動元に残っていると、デプロイ時の取り込みで同じ項目が再び追加される。
        migration = import_module(MIGRATION)
        categories = json.loads(SEED_FILE.read_text(encoding="utf-8"))["categories"]
        by_name = {c["name"]: {s["name"] for s in c["skills"]} for c in categories}
        order = [c["name"] for c in categories]

        self.assertEqual(by_name["Kubernetes"], set(migration.KUBERNETES_SKILL_NAMES))
        for source in migration.SOURCE_CATEGORIES:
            self.assertFalse(by_name[source] & by_name["Kubernetes"], source)
        self.assertEqual(order.index("Kubernetes"), order.index("コンテナ") + 1)
