from django.db import migrations

NEW_CATEGORY = "Kubernetes"
# 移動元の種類。新しい種類は、このうち登録されている先頭の種類の直後に置く。
SOURCE_CATEGORIES = ("コンテナ", "IaC")
KUBERNETES_SKILL_NAMES = (
    "Kubernetes",
    "Kubectl",
    "Minikube",
    "kind",
    "k3s",
    "Rancher",
    "OpenShift",
    "Skaffold",
    "Helm",
    "Kustomize",
    "Argo CD",
    "Flux",
    "Kubernetes Operators",
    "Cilium",
    "Calico",
    "Linkerd",
    "Knative",
    "Tekton",
    "Falco",
    "Lens",
)
SORT_ORDER_STEP = 10


def _merge_custom_skills(Skill, ProjectSkill):
    """共通マスタと同じ名前になった独自スキル項目を、使用実績を付け替えて統合する。"""
    moved = Skill.objects.filter(category=NEW_CATEGORY)
    masters = {s.name.casefold(): s for s in moved.filter(owner__isnull=True)}
    for custom in list(moved.filter(owner__isnull=False)):
        master = masters.get(custom.name.casefold())
        if master is None:
            continue
        # 同じ案件に両方の使用実績がある場合は、共通マスタ側を残す。
        already = list(
            ProjectSkill.objects.filter(skill=master).values_list(
                "project_id", flat=True
            )
        )
        ProjectSkill.objects.filter(skill=custom, project_id__in=already).delete()
        ProjectSkill.objects.filter(skill=custom).update(skill=master)
        custom.delete()


def _resequence(Skill, SkillCategory, order):
    """種類の並び順と、共通マスタの表示順を採番し直す。"""
    categories = {c.name: c for c in SkillCategory.objects.all()}
    for position, name in enumerate(order, start=1):
        categories[name].sort_order = position * SORT_ORDER_STEP
    SkillCategory.objects.bulk_update(categories.values(), ["sort_order"])

    rank = {name: position for position, name in enumerate(order)}
    skills = list(Skill.objects.filter(owner__isnull=True))
    skills.sort(
        key=lambda s: (
            rank.get(s.category, len(rank)),
            s.subcategory == "",
            s.subcategory.casefold(),
            s.name.casefold(),
            s.skill_id,
        )
    )
    for position, skill in enumerate(skills, start=1):
        skill.sort_order = position * SORT_ORDER_STEP
    Skill.objects.bulk_update(skills, ["sort_order"])


def add_kubernetes_category(apps, schema_editor):
    """種類「Kubernetes」を追加し、「コンテナ」「IaC」の関連項目を移す。"""
    Skill = apps.get_model("portfolio", "Skill")
    SkillCategory = apps.get_model("portfolio", "SkillCategory")
    ProjectSkill = apps.get_model("portfolio", "ProjectSkill")

    order = list(
        SkillCategory.objects.order_by("sort_order", "id").values_list(
            "name", flat=True
        )
    )
    anchor = next((name for name in SOURCE_CATEGORIES if name in order), None)
    # 種類が未登録の環境では、種データの取り込みが種データの順に登録する。
    if anchor is None:
        return

    SkillCategory.objects.get_or_create(name=NEW_CATEGORY, defaults={"sort_order": 0})
    if NEW_CATEGORY in order:
        order.remove(NEW_CATEGORY)
    order.insert(order.index(anchor) + 1, NEW_CATEGORY)

    names = {name.casefold() for name in KUBERNETES_SKILL_NAMES}
    for skill in Skill.objects.filter(category__in=SOURCE_CATEGORIES):
        if skill.name.casefold() in names:
            skill.category = NEW_CATEGORY
            skill.save(update_fields=["category"])

    _merge_custom_skills(Skill, ProjectSkill)
    _resequence(Skill, SkillCategory, order)


class Migration(migrations.Migration):
    dependencies = [
        ("portfolio", "0025_released_usernames_job_runs"),
    ]

    operations = [
        migrations.RunPython(add_kubernetes_category, migrations.RunPython.noop),
    ]
