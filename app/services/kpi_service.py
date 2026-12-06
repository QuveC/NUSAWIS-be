"""KPI dashboard (SDD 2 Dashboard Pemerintah & Pengelola, 8.2 GET /dashboard/stats).

Admin melihat seluruh sistem; Pengelola hanya wisata miliknya (SDD D-12). Statistik
pencarian hanya untuk Admin karena pencarian tidak terikat ke satu wisata.
Antrean log anonim dipindah ke database dulu supaya angkanya terbaru.
"""

from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.clock import as_utc, day_start_utc, local_today, local_tz
from app.crud.crud_operations import managed_filter
from app.models.business import Business
from app.models.destination import Category, DataStatus, Destination
from app.models.favorite import Favorite
from app.models.itinerary import Itinerary
from app.models.operations import VisitorLog, VisitType
from app.models.rating import Rating
from app.models.system import SearchLog, VisitLog
from app.models.user import User
from app.schemas.kpi import (
    AdminKpi,
    DailyCount,
    DashboardKpi,
    KeywordCount,
    RatingSummary,
    TopDestination,
)
from app.schemas.user import UserOut
from app.services import stats_service
from app.services.pengelola_service import manager_scope


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _daily(rows, start: date, end: date) -> list[DailyCount]:
    counts = {day: int(n) for day, n in rows}
    return [DailyCount(date=d, count=counts.get(d, 0)) for d in _days(start, end)]


def dashboard_kpi(db: Session, user: UserOut, days: int) -> DashboardKpi:
    stats_service.flush(db)
    scope = manager_scope(user)
    end = local_today()
    start = end - timedelta(days=days - 1)
    in_scope = managed_filter(scope)

    # Kunjungan halaman detail
    views = db.execute(
        select(VisitLog.day, func.count())
        .join(Destination, Destination.id == VisitLog.destination_id)
        .where(VisitLog.day >= start, in_scope)
        .group_by(VisitLog.day)
    ).all()
    top = db.execute(
        select(Destination.id, Destination.name, Destination.slug, func.count(VisitLog.id).label("views"))
        .join(VisitLog, VisitLog.destination_id == Destination.id)
        .where(VisitLog.day >= start, in_scope)
        .group_by(Destination.id, Destination.name, Destination.slug)
        .order_by(func.count(VisitLog.id).desc(), Destination.name)
        .limit(10)
    ).all()

    # Pengunjung masuk (input Pengelola), dikelompokkan per tanggal lokal
    visitor_rows = db.execute(
        select(VisitorLog.recorded_at, VisitorLog.count)
        .join(Destination, Destination.id == VisitorLog.destination_id)
        .where(
            VisitorLog.type == VisitType.IN,
            VisitorLog.recorded_at >= day_start_utc(start),
            in_scope,
        )
    ).all()
    visitors: dict[date, int] = {}
    tz = local_tz()
    for recorded_at, count in visitor_rows:
        day = as_utc(recorded_at).astimezone(tz).date()
        visitors[day] = visitors.get(day, 0) + count

    # Rating
    total, average, recent = db.execute(
        select(
            func.count(Rating.id),
            func.avg(Rating.score),
            func.sum(case((Rating.created_at >= day_start_utc(start), 1), else_=0)),
        )
        .join(Destination, Destination.id == Rating.destination_id)
        .where(in_scope)
    ).one()

    result = DashboardKpi(
        scope="all" if scope is None else "managed",
        start=start,
        end=end,
        views_per_day=_daily(views, start, end),
        top_destinations=[TopDestination(id=i, name=n, slug=s, views=v) for i, n, s, v in top],
        visitors_per_day=[DailyCount(date=d, count=visitors.get(d, 0)) for d in _days(start, end)],
        ratings=RatingSummary(
            total=total or 0,
            average=round(float(average), 2) if average is not None else None,
            new_in_period=int(recent or 0),
        ),
    )
    if scope is None:
        result.admin = _admin_kpi(db, start, end)
    return result


def _admin_kpi(db: Session, start: date, end: date) -> AdminKpi:
    alive = Destination.deleted_at.is_(None)
    by_status = dict(db.execute(select(Destination.status, func.count()).where(alive).group_by(Destination.status)).all())
    by_category = db.execute(
        select(Category.name, func.count(Destination.id))
        .outerjoin(Destination, (Destination.category_id == Category.id) & (Destination.status == DataStatus.PUBLISHED))
        .group_by(Category.id, Category.name)
        .order_by(Category.id)
    ).all()
    users = dict(db.execute(select(User.role, func.count()).group_by(User.role)).all())
    businesses = dict(db.execute(select(Business.status, func.count()).group_by(Business.status)).all())

    first_page = (SearchLog.day >= start) & (SearchLog.page == 1)
    searches = db.execute(select(SearchLog.day, func.count()).where(first_page).group_by(SearchLog.day)).all()
    keyword_count = func.count(SearchLog.id)
    top_keywords = db.execute(
        select(SearchLog.keyword, keyword_count)
        .where(first_page, SearchLog.keyword.is_not(None))
        .group_by(SearchLog.keyword)
        .order_by(keyword_count.desc(), SearchLog.keyword)
        .limit(10)
    ).all()
    zero = db.execute(
        select(SearchLog.keyword, keyword_count)
        .where(first_page, SearchLog.keyword.is_not(None), SearchLog.result_count == 0)
        .group_by(SearchLog.keyword)
        .order_by(keyword_count.desc(), SearchLog.keyword)
        .limit(10)
    ).all()

    return AdminKpi(
        destinations_by_status={s.value: by_status.get(s, 0) for s in DataStatus},
        deleted_destinations=db.scalar(select(func.count()).select_from(Destination).where(Destination.deleted_at.is_not(None))) or 0,
        published_by_category={name: count for name, count in by_category},
        users_by_role={role.value: count for role, count in users.items()},
        businesses_by_status={status.value: count for status, count in businesses.items()},
        favorites_total=db.scalar(select(func.count()).select_from(Favorite)) or 0,
        itineraries_total=db.scalar(select(func.count()).select_from(Itinerary)) or 0,
        searches_per_day=_daily(searches, start, end),
        top_keywords=[KeywordCount(keyword=k, count=c) for k, c in top_keywords],
        zero_result_keywords=[KeywordCount(keyword=k, count=c) for k, c in zero],
    )
