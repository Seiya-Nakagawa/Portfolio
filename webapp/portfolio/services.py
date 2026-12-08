"""公開 API・エクスポートが共有する、実績 DB からの表示データ生成ロジック。"""

from dataclasses import dataclass
from datetime import date

from django.db.models import F

from portfolio.experience import (
    ProjectPeriod,
    SkillUsage,
    aggregate_skill_experience,
    calculate_stars,
    format_experience,
)
from portfolio.models import (
    Certification,
    Project,
    ProjectSkill,
    SiteInfo,
    Skill,
    SkillCategory,
    Work,
)


@dataclass(frozen=True)
class SkillRow:
    """実績のあるスキル項目 1 件分の集計結果。"""

    skill: Skill
    months: int
    start_year: int
    years: str


def ordered_skills(owner) -> list[Skill]:
    """共通マスタと指定ユーザーの独自スキル項目を、種類 → サブカテゴリ → 表示順の順で返す。

    種類間は各種類の共通マスタの sort_order 最小値の昇順（共通マスタのない種類は種類マスタの
    順）、種類内のサブカテゴリ間は各サブカテゴリの sort_order 最小値の昇順とし、
    サブカテゴリ未設定の項目は種類内の末尾に置く。独自スキル項目は、同じ種類の共通マスタの後ろに
    サブカテゴリ ＞ 名前の昇順で並べる。
    """
    skills = list(Skill.objects.visible_to(owner).order_by("sort_order"))
    masters = [s for s in skills if s.owner_id is None]
    category_order: dict[str, int] = {}
    subcategory_order: dict[tuple[str, str], int] = {}
    for skill in masters:
        category_order.setdefault(skill.category, skill.sort_order)
        subcategory_order.setdefault(
            (skill.category, skill.subcategory), skill.sort_order
        )
    master_less = {s.category for s in skills} - category_order.keys()
    master_less_order = {
        name: sort_order
        for name, sort_order in SkillCategory.objects.filter(
            name__in=master_less
        ).values_list("name", "sort_order")
    }

    def category_key(skill: Skill) -> tuple:
        if skill.category in category_order:
            return (0, category_order[skill.category], skill.category)
        return (1, master_less_order.get(skill.category, 0), skill.category)

    def key(skill: Skill) -> tuple:
        custom = skill.owner_id is not None
        return (
            category_key(skill),
            custom,
            skill.subcategory == "",
            0 if custom else subcategory_order[(skill.category, skill.subcategory)],
            skill.subcategory,
            skill.name.casefold() if custom else "",
            0 if custom else skill.sort_order,
            skill.skill_id,
        )

    return sorted(skills, key=key)


def format_year_month(value: date) -> str:
    """年月の表示形式（YYYY年MM月）に整形する。"""
    return f"{value.year}年{value.month:02d}月"


def ordered_certifications(owner) -> list[Certification]:
    """取得年月の古い順（同じ取得年月は登録の古い順）で返す。"""
    return list(
        Certification.objects.for_owner(owner).order_by(
            "acquired_on", "certification_id"
        )
    )


def ordered_works(owner) -> list[Work]:
    """実績年月の新しい順（未設定は末尾。同じ年月は登録の新しい順）で返す。"""
    return list(
        Work.objects.for_owner(owner).order_by(
            F("achieved_on").desc(nulls_last=True), "-work_id"
        )
    )


def build_skill_rows(owner, today: date) -> list[SkillRow]:
    """指定ユーザーの使用実績のあるスキル項目を表示順に集計して返す。"""
    projects = [
        ProjectPeriod(p.project_id, p.start_year_month, p.end_year_month)
        for p in Project.objects.for_owner(owner)
    ]
    usages = [
        SkillUsage(project_id, skill_id, start, end)
        for project_id, skill_id, start, end in ProjectSkill.objects.filter(
            project__owner=owner
        ).values_list("project_id", "skill_id", "start_year_month", "end_year_month")
    ]
    experiences = aggregate_skill_experience(projects, usages, today)

    rows = []
    for skill in ordered_skills(owner):
        experience = experiences.get(skill.skill_id)
        if experience is None:
            continue
        rows.append(
            SkillRow(
                skill=skill,
                months=experience.months,
                start_year=experience.start_year,
                years=format_experience(experience.months),
            )
        )
    return rows


def build_skills_payload(owner, today: date) -> dict:
    """スキル API のレスポンス。案件情報は含めない。"""
    return {
        "generated_at": today.isoformat(),
        "skills": [
            {
                "category": row.skill.category,
                "name": row.skill.name,
                "months": row.months,
                "years": row.years,
                "stars": calculate_stars(row.months),
            }
            for row in build_skill_rows(owner, today)
        ],
    }


def build_certifications_payload(owner) -> list[dict]:
    return [
        {"name": c.name, "date": format_year_month(c.acquired_on), "org": c.org}
        for c in ordered_certifications(owner)
    ]


def build_works_payload(owner) -> list[dict]:
    """実績 API のレスポンス。未設定の任意項目（サムネイル・リンク）はキーごと省略する。"""
    payload = []
    for work in ordered_works(owner):
        item = {
            "title": work.title,
            "desc_ja": work.desc_ja,
            "desc_en": work.desc_en,
            "tags": work.tags,
        }
        if work.achieved_on:
            item["date"] = format_year_month(work.achieved_on)
        for key in ("thumbnail", "github_url", "live_url"):
            value = getattr(work, key)
            if value:
                item[key] = value
        payload.append(item)
    return payload


def calculate_age(birth_date: date, today: date) -> int:
    """満年齢を返す。"""
    before_birthday = (today.month, today.day) < (birth_date.month, birth_date.day)
    return today.year - birth_date.year - before_birthday


def format_copyright(start_year: int, today: date) -> str:
    """著作権の年表記を返す。開始年と現在の年が同じ場合は 1 つの年のみとする。"""
    if start_year >= today.year:
        return str(start_year)
    return f"{start_year}-{today.year}"


def build_site_payload(owner, today: date) -> dict | None:
    """サイト情報 API のレスポンス。生年月日は含めず、年齢のみ返す。未登録の場合は None。"""
    info = SiteInfo.objects.for_owner(owner).first()
    if info is None:
        return None
    return {
        "name": info.name,
        "typing_titles": info.typing_titles,
        "catchphrase": info.catchphrase,
        "intro": info.intro,
        "age": calculate_age(info.birth_date, today),
        "job": info.job,
        "education": info.education,
        "location": info.location,
        "hobby": info.hobby,
        "github_url": info.github_url,
        "contact_message": info.contact_message,
        "contact_form_url": info.contact_form_url,
        "copyright": format_copyright(info.copyright_start_year, today),
    }
