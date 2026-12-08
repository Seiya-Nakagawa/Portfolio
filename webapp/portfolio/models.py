import uuid

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

# 年月は YYYY-MM 形式の文字列で保持する。
YEAR_MONTH_VALIDATOR = RegexValidator(
    regex=r"^\d{4}-(0[1-9]|1[0-2])$",
    message="年月は YYYY-MM 形式で入力してください。",
)

# skill_id は半角英小文字・数字・ハイフンで構成する。
SKILL_ID_VALIDATOR = RegexValidator(
    regex=r"^[a-z0-9-]+$",
    message="skill_id は半角英小文字・数字・ハイフンで入力してください。",
)

# 案件識別子の自動採番に使う接頭辞と、UUID から切り出す桁数。
PROJECT_ID_PREFIX = "p-"
PROJECT_ID_HEX_LENGTH = 12


def generate_project_id() -> str:
    """案件の識別子をサーバー側で自動採番する。"""
    return f"{PROJECT_ID_PREFIX}{uuid.uuid4().hex[:PROJECT_ID_HEX_LENGTH]}"


class OwnedQuerySet(models.QuerySet):
    """所有者（`owner`）で絞り込む共通の取得口。

    所有者ごとのデータは必ず `for_owner` を経由して取得し、各 API・集計・生成の個別実装に
    所有者の絞り込みを委ねない（基本設計書 4.13）。
    """

    def for_owner(self, owner):
        """指定したユーザー（またはユーザーの id）が所有する行のみを返す。"""
        return self.filter(owner=owner)


class SkillQuerySet(OwnedQuerySet):
    def visible_to(self, owner):
        """共通マスタ（所有者なし）と、指定したユーザーの独自スキル項目を返す。"""
        return self.filter(models.Q(owner__isnull=True) | models.Q(owner=owner))


def owner_field() -> models.ForeignKey:
    """所有するユーザー。ユーザーの削除時は所有する行をまとめて削除する。"""
    return models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="所有者",
        on_delete=models.CASCADE,
        db_column="owner_id",
        related_name="+",
    )


class SkillCategory(models.Model):
    """スキル項目の種類マスタ。種類の一覧と並び順を保持する。"""

    name = models.CharField("種類名", max_length=64, unique=True)
    sort_order = models.PositiveIntegerField("表示順")

    class Meta:
        db_table = "skill_categories"
        verbose_name = "スキル項目の種類"
        verbose_name_plural = "スキル項目の種類"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class Skill(models.Model):
    """スキル項目マスタ。"""

    skill_id = models.CharField(
        "スキル項目ID",
        max_length=64,
        primary_key=True,
        validators=[SKILL_ID_VALIDATOR],
    )
    category = models.CharField("種類", max_length=64)
    subcategory = models.CharField(
        "サブカテゴリ", max_length=64, blank=True, default=""
    )
    name = models.CharField("表示名", max_length=128)
    sort_order = models.PositiveIntegerField("表示順")
    # 種データ（マスタ）から登録した項目は真とし、画面から削除できない。利用者が追加した項目は偽。
    is_master = models.BooleanField("マスタ項目", default=False)
    # 共通マスタは所有者なし（空）、独自スキル項目はそのユーザーが所有する。
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="所有者",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        db_column="owner_id",
        related_name="+",
    )

    objects = SkillQuerySet.as_manager()

    class Meta:
        db_table = "skills"
        verbose_name = "スキル項目"
        verbose_name_plural = "スキル項目"
        ordering = ["category", "sort_order"]

    def __str__(self) -> str:
        return f"{self.category} / {self.name}"


# 担当工程の選択肢。出力順に並べる。
PROJECT_PHASES = [
    "要件定義",
    "基本設計",
    "詳細設計",
    "実装",
    "単体テスト",
    "結合テスト",
    "総合テスト",
    "運用・保守",
]
# 担当工程を 1 つの文字列に保持するときの区切り。
PROJECT_PHASE_SEPARATOR = "、"


class Project(models.Model):
    """案件実績（期間）。"""

    project_id = models.CharField(
        "案件ID",
        max_length=64,
        primary_key=True,
        default=generate_project_id,
        editable=False,
    )
    name = models.CharField("案件名", max_length=255)
    start_year_month = models.CharField(
        "開始年月", max_length=7, validators=[YEAR_MONTH_VALIDATOR]
    )
    # 継続中の案件は空文字列とする。
    end_year_month = models.CharField(
        "終了年月",
        max_length=7,
        blank=True,
        default="",
        validators=[YEAR_MONTH_VALIDATOR],
    )
    skills = models.ManyToManyField(
        Skill, through="ProjectSkill", related_name="projects"
    )
    # 以下は職務経歴書にのみ用いる任意項目。
    company = models.ForeignKey(
        "Company",
        verbose_name="会社",
        null=True,
        blank=True,
        on_delete=models.RESTRICT,
        db_column="company_id",
        related_name="projects",
    )
    team_size = models.CharField("体制", max_length=64, blank=True, default="")
    overview = models.TextField("案件概要", blank=True, default="")
    # 1 行を 1 項目とする。
    tasks = models.TextField("業務内容", blank=True, default="")
    # 選択した工程を PROJECT_PHASES の順に PROJECT_PHASE_SEPARATOR で連結して保持する。
    phases = models.CharField("担当工程", max_length=255, blank=True, default="")
    # 1 行を 1 項目（例: AWS、Python 3.14）とする。
    environment = models.TextField("環境・言語", blank=True, default="")
    owner = owner_field()

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "projects"
        verbose_name = "案件実績"
        verbose_name_plural = "案件実績"
        ordering = ["start_year_month"]

    def __str__(self) -> str:
        return self.name


class ProjectSkill(models.Model):
    """案件ごとの使用スキル実績（縦持ち）。"""

    # 複合主キー（project_id + skill_id）。同一の組み合わせの重複登録を防ぐ。
    pk = models.CompositePrimaryKey("project", "skill")
    project = models.ForeignKey(
        Project,
        verbose_name="案件",
        on_delete=models.CASCADE,
        db_column="project_id",
        related_name="project_skills",
    )
    skill = models.ForeignKey(
        Skill,
        verbose_name="スキル項目",
        on_delete=models.RESTRICT,
        db_column="skill_id",
        related_name="project_skills",
    )
    # バージョンの概念がない項目や特定しない場合は空文字列とする。
    version = models.CharField("バージョン", max_length=64, blank=True, default="")
    # 使用期間。空文字列の場合は案件の期間（開始年月・終了年月）を引き継ぐ。
    start_year_month = models.CharField(
        "使用開始年月",
        max_length=7,
        blank=True,
        default="",
        validators=[YEAR_MONTH_VALIDATOR],
    )
    end_year_month = models.CharField(
        "使用終了年月",
        max_length=7,
        blank=True,
        default="",
        validators=[YEAR_MONTH_VALIDATOR],
    )

    class Meta:
        db_table = "project_skills"
        verbose_name = "案件使用スキル"
        verbose_name_plural = "案件使用スキル"

    def __str__(self) -> str:
        return f"{self.project_id} / {self.skill_id}"


class Certification(models.Model):
    """資格。"""

    certification_id = models.AutoField("資格ID", primary_key=True)
    name = models.CharField("資格名", max_length=255)
    # 年月の粒度で管理し、その月の 1 日を保持する。表示（YYYY年MM月）は出力時に整形する。
    acquired_on = models.DateField("取得年月")
    org = models.CharField("発行団体", max_length=255)
    owner = owner_field()

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "certifications"
        verbose_name = "資格"
        verbose_name_plural = "資格"
        ordering = ["acquired_on", "certification_id"]

    def __str__(self) -> str:
        return self.name


class Work(models.Model):
    """実績（Works）。"""

    work_id = models.AutoField("実績ID", primary_key=True)
    title = models.CharField("タイトル", max_length=255)
    desc_ja = models.TextField("説明文（日本語）")
    desc_en = models.TextField("説明文（英語）", blank=True, default="")
    # 使用技術タグの一覧（JSON 配列）。
    tags = models.JSONField("使用技術タグ", blank=True, default=list)
    thumbnail = models.CharField("サムネイル", max_length=255, blank=True, default="")
    github_url = models.URLField("GitHub URL", max_length=255, blank=True, default="")
    live_url = models.URLField("公開 URL", max_length=255, blank=True, default="")
    # 年月の粒度で管理し、その月の 1 日を保持する。日付導入前の登録分は未設定（null）を許容する。
    achieved_on = models.DateField("実績年月", null=True)
    owner = owner_field()

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "works"
        verbose_name = "実績"
        verbose_name_plural = "実績"
        ordering = [models.F("achieved_on").desc(nulls_last=True), "-work_id"]

    def __str__(self) -> str:
        return self.title


class SiteInfo(models.Model):
    """サイト全体の表示情報（Hero・About・Contact・フッター）。ユーザーごとに 1 行。"""

    site_info_id = models.AutoField("サイト情報ID", primary_key=True)
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="所有者",
        on_delete=models.CASCADE,
        db_column="owner_id",
        related_name="+",
    )
    name = models.CharField("氏名", max_length=255)
    # Hero のタイピングアニメーションに表示する肩書きの一覧（JSON 配列）。
    typing_titles = models.JSONField("肩書き", default=list)
    catchphrase = models.CharField("キャッチコピー", max_length=255)
    intro = models.TextField("自己紹介文")
    birth_date = models.DateField("生年月日")
    job = models.CharField("職業", max_length=255)
    education = models.CharField("学歴", max_length=255)
    location = models.CharField("居住地", max_length=255)
    hobby = models.CharField("趣味", max_length=255)
    github_url = models.URLField("GitHub URL", max_length=255)
    contact_message = models.TextField("Contact の案内文")
    contact_form_url = models.URLField("問い合わせフォーム URL", max_length=1024)
    copyright_start_year = models.PositiveSmallIntegerField("著作権の開始年")

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "site_info"
        verbose_name = "サイト情報"
        verbose_name_plural = "サイト情報"

    def __str__(self) -> str:
        return self.name


class Company(models.Model):
    """会社（職務経歴書の開発経歴・副業の見出し単位）。"""

    KIND_MAIN = "main"
    KIND_SIDE = "side"
    KIND_CHOICES = [(KIND_MAIN, "本業"), (KIND_SIDE, "副業")]

    company_id = models.AutoField("会社ID", primary_key=True)
    name = models.CharField("会社名", max_length=255)
    department = models.CharField("部署名", max_length=255, blank=True, default="")
    employment_type = models.CharField(
        "雇用・契約形態", max_length=64, blank=True, default=""
    )
    kind = models.CharField("区分", max_length=8, choices=KIND_CHOICES)
    start_year_month = models.CharField(
        "在籍開始年月", max_length=7, validators=[YEAR_MONTH_VALIDATOR]
    )
    # 在籍中は空文字列とする。
    end_year_month = models.CharField(
        "在籍終了年月",
        max_length=7,
        blank=True,
        default="",
        validators=[YEAR_MONTH_VALIDATOR],
    )
    # 会社概要は職務経歴書に記載する文言をそのまま保持する（集計に用いない）。
    capital = models.CharField("資本金", max_length=64, blank=True, default="")
    employees = models.CharField("従業員数", max_length=64, blank=True, default="")
    offices = models.CharField("拠点数", max_length=64, blank=True, default="")
    annual_sales = models.CharField("年商", max_length=64, blank=True, default="")
    founded = models.CharField("設立", max_length=64, blank=True, default="")
    owner = owner_field()

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "companies"
        verbose_name = "会社"
        verbose_name_plural = "会社"
        ordering = ["kind", "-start_year_month", "company_id"]

    def __str__(self) -> str:
        return self.name


# 職務経歴書の文章項目のキー。画面から追加・削除しない。
SKILLSHEET_TEXT_KEYS = {
    "full_name": "氏名",
    "summary": "職務概要",
    "strengths": "活かせる経験・得意分野",
    "self_pr": "自己PR",
}


class SkillsheetText(models.Model):
    """職務経歴書の文章項目。項目ごとに最新版のみを保持する。"""

    skillsheet_text_id = models.AutoField("文章項目ID", primary_key=True)
    owner = owner_field()
    text_key = models.CharField("項目キー", max_length=32)
    body = models.TextField("内容")
    updated_at = models.DateTimeField("最終更新日時")

    objects = OwnedQuerySet.as_manager()

    class Meta:
        db_table = "skillsheet_texts"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "text_key"], name="uniq_skillsheet_text_owner_key"
            )
        ]
        verbose_name = "職務経歴書の文章項目"
        verbose_name_plural = "職務経歴書の文章項目"

    def __str__(self) -> str:
        return self.text_key


class UserProfile(models.Model):
    """ユーザーのプロフィール（公開設定・規約の同意状況）。1 ユーザーに 1 行。"""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="ユーザー",
        primary_key=True,
        on_delete=models.CASCADE,
        db_column="user_id",
        related_name="profile",
    )
    is_public = models.BooleanField("公開する", default=False)
    # 未同意の場合は空。
    terms_version = models.CharField(
        "同意した利用規約の版", max_length=32, blank=True, default=""
    )
    privacy_version = models.CharField(
        "同意したプライバシーポリシーの版", max_length=32, blank=True, default=""
    )
    agreed_at = models.DateTimeField("同意日時", null=True, blank=True)

    class Meta:
        db_table = "user_profiles"
        verbose_name = "ユーザーのプロフィール"
        verbose_name_plural = "ユーザーのプロフィール"

    def __str__(self) -> str:
        return str(self.user_id)


class UsageDaily(models.Model):
    """利用状況の日次集計値。ユーザーを参照しない（退会後も集計値を残すため）。"""

    METRIC_SIGNUP = "signup"
    METRIC_WITHDRAWAL = "withdrawal"
    METRIC_SKILLSHEET_PDF = "skillsheet_pdf"
    METRIC_SKILLSHEET_MD = "skillsheet_md"
    METRIC_CHOICES = [
        (METRIC_SIGNUP, "サインアップ数"),
        (METRIC_WITHDRAWAL, "退会数"),
        (METRIC_SKILLSHEET_PDF, "職務経歴書 PDF の生成回数"),
        (METRIC_SKILLSHEET_MD, "職務経歴書 Markdown の生成回数"),
    ]

    pk = models.CompositePrimaryKey("usage_date", "metric")
    usage_date = models.DateField("集計日")
    metric = models.CharField("指標", max_length=32, choices=METRIC_CHOICES)
    count = models.PositiveIntegerField("件数", default=0)

    class Meta:
        db_table = "usage_daily"
        verbose_name = "利用状況の日次集計"
        verbose_name_plural = "利用状況の日次集計"

    def __str__(self) -> str:
        return f"{self.usage_date} / {self.metric}"


class RateLimitCounter(models.Model):
    """流量制限の回数。複数のワーカーで共有するため実績 DB に保持する。

    識別子（接続元の IP アドレス・ユーザーの id）はハッシュ化して保存し、生の値を残さない。
    """

    scope = models.CharField("対象", max_length=32)
    identifier = models.CharField("識別子（ハッシュ）", max_length=64)
    window_start = models.PositiveBigIntegerField("区間の開始（UNIX 秒）")
    count = models.PositiveIntegerField("回数", default=0)

    class Meta:
        db_table = "rate_limit_counters"
        verbose_name = "流量制限の回数"
        verbose_name_plural = "流量制限の回数"
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "identifier", "window_start"],
                name="uniq_rate_limit_window",
            )
        ]

    def __str__(self) -> str:
        return f"{self.scope} / {self.window_start}"


class ReleasedUsername(models.Model):
    """変更・退会で解放したユーザー名の予約。

    解放から一定期間は他のユーザーが取得できないようにする。旧 URL を別のユーザーが取得して
    成りすますのを防ぐため。ユーザーを参照しない（退会後も予約を残すため）。
    """

    username = models.CharField("ユーザー名", max_length=150, primary_key=True)
    released_at = models.DateTimeField("解放日時")
    # 変更で解放した場合の元のユーザーの id（本人は期間内でも取り直せる）。退会の場合は空とする。
    # 外部キーにはせず、退会によるユーザーの削除と連動させない。
    released_by = models.PositiveIntegerField("解放したユーザーの id", null=True)

    class Meta:
        db_table = "released_usernames"
        verbose_name = "解放したユーザー名"
        verbose_name_plural = "解放したユーザー名"

    def __str__(self) -> str:
        return self.username


class JobRun(models.Model):
    """定期ジョブの最終成功時刻。死活監視で、ジョブの失敗・欠落を検知するために用いる。"""

    JOB_DAILY_MAINTENANCE = "daily_maintenance"

    job_name = models.CharField("ジョブ名", max_length=64, primary_key=True)
    succeeded_at = models.DateTimeField("最終成功日時")

    class Meta:
        db_table = "job_runs"
        verbose_name = "定期ジョブの実行"
        verbose_name_plural = "定期ジョブの実行"

    def __str__(self) -> str:
        return self.job_name
