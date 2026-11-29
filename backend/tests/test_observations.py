"""Dars kuzatuvi (observations/, owner 2026-11-29): the administration —
Rahbar, Admin, Kuzatuvchi, the developer — scores a lesson against the
checklist; the teacher sees it, may answer, and hears of it."""

from datetime import timedelta

import pytest
from django.utils import timezone

from journal.models import JournalClass
from notifications.models import Notification
from observations.models import Criterion, Observation
from schools.models import AcademicYear

pytestmark = pytest.mark.django_db
URL = '/api/observations/'


@pytest.fixture
def criteria():
    # the data migration seeded the 8 standard ones
    return list(Criterion.objects.filter(active=True))


@pytest.fixture
def rahbar(make_user):
    return make_user('rahbar@x.uz', role='boshliq', approved=True)


def scores(criteria, value=4):
    return {str(c.id): value for c in criteria}


def visit(client, teacher, criteria, **extra):
    body = {'teacher': teacher.id, 'date': timezone.localdate().isoformat(), 'topic': 'Nyuton qonunlari',
            'scores': scores(criteria), 'strengths': 'Faol dars', 'recommendations': "Ko'proq tajriba", **extra}
    return client.post(URL, body, format='json')


def test_the_standard_checklist_is_there(criteria):
    assert len(criteria) == 8 and criteria[0].text.startswith('Dars maqsadi')


def test_rahbar_observes_and_the_teacher_hears_of_it(as_user, rahbar, teacher, criteria):
    jc = JournalClass.objects.create(teacher=teacher, name='8-A', school='Iftixor', subject='fizika',
                                     year=AcademicYear.current())
    resp = visit(as_user(rahbar), teacher, criteria, journal_class=jc.id,
                 scores={**scores(criteria, 5), str(criteria[0].id): 3})
    assert resp.status_code == 201, resp.data
    o = Observation.objects.get()
    assert o.class_label == '8-A · Iftixor' and o.fan == 'fizika' and o.observer == rahbar
    assert o.average == round((3 + 5 * 7) / 8, 2) and len(o.items) == 8
    n = Notification.objects.get(user=teacher, kind='kuzatuv')
    assert n.url == f'/kuzatuv/{o.id}' and '8-A' in n.body

    # the teacher sees it (and that marks it seen), answers; the observer hears of the answer
    client = as_user(teacher)
    got = client.get(f'{URL}{o.id}/').data
    assert got['can_reply'] and not got['can_edit'] and got['items'][0]['score'] == 3
    o.refresh_from_db()
    assert o.seen_at is not None
    assert client.post(f'{URL}{o.id}/reply/', {'reply': 'Rahmat, inobatga olaman'}, format='json').status_code == 200
    assert Notification.objects.filter(user=rahbar, kind='kuzatuv').exists()
    assert [x['id'] for x in client.get(URL).data] == [o.id]


def test_kuzatuvchi_observes_too_but_teachers_do_not(as_user, observer, teacher, make_user, criteria):
    assert visit(as_user(observer), teacher, criteria).status_code == 201
    other = make_user('t2@x.uz', approved=True)
    assert visit(as_user(other), teacher, criteria).status_code == 403
    # and a teacher sees only the visits to their own lessons
    assert as_user(other).get(URL).data == []


def test_every_criterion_must_be_scored_and_no_future_dates(as_user, rahbar, teacher, criteria):
    client = as_user(rahbar)
    partial = scores(criteria)
    partial.pop(str(criteria[0].id))
    assert visit(client, teacher, criteria, scores=partial).status_code == 400
    assert visit(client, teacher, criteria, scores=scores(criteria, 6)).status_code == 400
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    assert visit(client, teacher, criteria, date=tomorrow).status_code == 400
    assert visit(client, rahbar, criteria).status_code == 400  # not one's own lesson / not a teacher


def test_only_its_observer_edits_and_admins_delete(as_user, rahbar, observer, teacher, admin, criteria):
    o_id = visit(as_user(observer), teacher, criteria).data['id']
    assert as_user(rahbar).patch(f'{URL}{o_id}/', {'topic': 'x'}, format='json').status_code == 403
    resp = as_user(observer).patch(f'{URL}{o_id}/', {'scores': scores(criteria, 2)}, format='json')
    assert resp.status_code == 200 and resp.data['average'] == 2
    assert as_user(observer).delete(f'{URL}{o_id}/').status_code == 403   # Kuzatuvchi doesn't delete
    assert as_user(teacher).delete(f'{URL}{o_id}/').status_code == 403
    assert as_user(admin).delete(f'{URL}{o_id}/').status_code == 204


def test_editing_the_checklist_keeps_old_visits(as_user, rahbar, admin, observer, teacher, criteria):
    o_id = visit(as_user(rahbar), teacher, criteria).data['id']
    items = [{'id': criteria[0].id, 'text': 'Maqsad'}, {'text': 'Yangi mezon'}]
    assert as_user(observer).put(f'{URL}criteria/', {'items': items}, format='json').status_code == 403
    resp = as_user(admin).put(f'{URL}criteria/', {'items': items}, format='json')
    assert resp.status_code == 200 and [c['text'] for c in resp.data] == ['Maqsad', 'Yangi mezon']
    old = Observation.objects.get(pk=o_id)
    assert len(old.items) == 8 and old.items[0]['text'].startswith('Dars maqsadi')


def test_teacher_picker_lists_teachers_with_classes(as_user, rahbar, teacher):
    JournalClass.objects.create(teacher=teacher, name='7-B', school='Iftixor', subject='steam',
                                year=AcademicYear.current())
    rows = as_user(rahbar).get(f'{URL}teachers/').data
    mine = next(r for r in rows if r['id'] == teacher.id)
    assert [c['label'] for c in mine['classes']] == ['7-B · Iftixor']
    assert all(r['id'] != rahbar.id for r in rows)
    assert as_user(teacher).get(f'{URL}teachers/').status_code == 403
