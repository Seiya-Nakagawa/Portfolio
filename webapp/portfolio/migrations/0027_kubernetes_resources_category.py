from django.db import migrations

NEW_CATEGORY = "Kubernetes リソース"
# 新しい種類は、この種類の直後に置く。
ANCHOR_CATEGORY = "Kubernetes"
SORT_ORDER_STEP = 10


def add_kubernetes_resources_category(apps, schema_editor):
    """種類「Kubernetes リソース」を「Kubernetes」の直後に追加する。

    スキル項目はデプロイ時の種データの取り込みで追加する。取り込みは未登録の種類を末尾に置くため、
    先に種類だけを正しい位置へ登録しておく。
    """
    SkillCategory = apps.get_model("portfolio", "SkillCategory")

    order = list(
        SkillCategory.objects.order_by("sort_order", "id").values_list(
            "name", flat=True
        )
    )
    # 種類が未登録の環境では、種データの取り込みが種データの順に登録する。
    if ANCHOR_CATEGORY not in order:
        return

    SkillCategory.objects.get_or_create(name=NEW_CATEGORY, defaults={"sort_order": 0})
    if NEW_CATEGORY in order:
        order.remove(NEW_CATEGORY)
    order.insert(order.index(ANCHOR_CATEGORY) + 1, NEW_CATEGORY)

    categories = {c.name: c for c in SkillCategory.objects.all()}
    for position, name in enumerate(order, start=1):
        categories[name].sort_order = position * SORT_ORDER_STEP
    SkillCategory.objects.bulk_update(categories.values(), ["sort_order"])


class Migration(migrations.Migration):
    dependencies = [
        ("portfolio", "0026_kubernetes_category"),
    ]

    operations = [
        migrations.RunPython(
            add_kubernetes_resources_category, migrations.RunPython.noop
        ),
    ]
