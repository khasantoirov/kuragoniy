"""Sxema yig'ish: one's own circuits, sharing with colleagues, copies and
the drawing check (circuits/serializers.clean_data)."""

import pytest

from circuits.models import Circuit

pytestmark = pytest.mark.django_db

LED_DEMO = {
    'parts': [
        {'id': 'b1', 'type': 'battery', 'x': 100, 'y': 200, 'rot': 90, 'props': {'v': 4.5}},
        {'id': 'r1', 'type': 'resistor', 'x': 220, 'y': 120, 'rot': 0, 'props': {'r': 220}},
        {'id': 'd1', 'type': 'led', 'x': 340, 'y': 200, 'rot': 90, 'props': {'color': 'red'}},
    ],
    'wires': [
        {'id': 'w1', 'a': ['b1', 0], 'b': ['r1', 0]},
        {'id': 'w2', 'a': ['r1', 1], 'b': ['d1', 0]},
        {'id': 'w3', 'a': ['d1', 1], 'b': ['b1', 1]},
    ],
}


def test_a_teacher_saves_and_edits_their_circuit(as_user, teacher):
    api = as_user(teacher)
    r = api.post('/api/circuits/', {'title': '  LED  va rezistor ', 'data': LED_DEMO}, format='json', HTTP_X_FAN='steam')
    assert r.status_code == 201, r.data
    assert r.data['title'] == 'LED va rezistor'
    assert r.data['mine'] is True and r.data['shared'] is False
    assert [p['type'] for p in r.data['data']['parts']] == ['battery', 'resistor', 'led']
    cid = r.data['id']
    r = api.patch(f'/api/circuits/{cid}/', {'title': 'Yangi nom', 'shared': True}, format='json')
    assert r.status_code == 200 and r.data['shared'] is True
    assert [c['id'] for c in api.get('/api/circuits/', HTTP_X_FAN='steam').data] == [cid]


def test_the_third_step_parts_are_kept(as_user, teacher):
    """Tugma, motor, zummer and kondensator (with its µF) save like the rest."""
    data = {
        'parts': [
            {'id': 'b1', 'type': 'battery', 'x': 100, 'y': 200, 'rot': 90, 'props': {'v': 9}},
            {'id': 'k1', 'type': 'button', 'x': 220, 'y': 120, 'rot': 0, 'props': {}},
            {'id': 'm1', 'type': 'motor', 'x': 340, 'y': 200, 'rot': 90, 'props': {}},
            {'id': 'z1', 'type': 'buzzer', 'x': 460, 'y': 200, 'rot': 90, 'props': {}},
            {'id': 'c1', 'type': 'capacitor', 'x': 580, 'y': 200, 'rot': 270, 'props': {'c': 4700}},
        ],
        'wires': [{'id': 'w1', 'a': ['b1', 0], 'b': ['k1', 0]}, {'id': 'w2', 'a': ['k1', 1], 'b': ['m1', 0]}],
    }
    r = as_user(teacher).post('/api/circuits/', {'title': 'Motor', 'data': data}, format='json')
    assert r.status_code == 201, r.data
    parts = r.data['data']['parts']
    assert [p['type'] for p in parts] == ['battery', 'button', 'motor', 'buzzer', 'capacitor']
    assert parts[4]['props'] == {'c': 4700} and parts[4]['rot'] == 270


def test_others_see_only_shared_ones_and_cannot_change_them(as_user, teacher, make_user):
    mine = Circuit.objects.create(owner=teacher, title='Shaxsiy', data=LED_DEMO, fan='steam')
    shared = Circuit.objects.create(owner=teacher, title='Ulashilgan', data=LED_DEMO, fan='steam', shared=True)
    other = make_user('other@example.com', approved=True)
    api = as_user(other)
    assert api.get('/api/circuits/').data == []
    assert [c['id'] for c in api.get('/api/circuits/?shared=1').data] == [shared.id]
    assert api.get(f'/api/circuits/{mine.id}/').status_code == 404
    r = api.get(f'/api/circuits/{shared.id}/')
    assert r.status_code == 200 and r.data['mine'] is False
    assert api.patch(f'/api/circuits/{shared.id}/', {'title': 'x'}, format='json').status_code == 403
    assert api.delete(f'/api/circuits/{shared.id}/').status_code == 403
    r = api.post(f'/api/circuits/{shared.id}/copy/')
    assert r.status_code == 201
    assert (r.data['title'], r.data['mine'], r.data['copied_from']) == ('Ulashilgan (nusxa)', True, shared.id)
    assert api.post(f'/api/circuits/{mine.id}/copy/').status_code == 404


def test_the_list_is_per_window(as_user, teacher):
    Circuit.objects.create(owner=teacher, title='Fizika', data={}, fan='fizika')
    Circuit.objects.create(owner=teacher, title='STEAM', data={}, fan='steam')
    teacher.subjects = ['fizika', 'steam']
    teacher.save()
    api = as_user(teacher)
    assert [c['title'] for c in api.get('/api/circuits/', HTTP_X_FAN='fizika').data] == ['Fizika']
    r = api.post('/api/circuits/', {'title': 'Yangi', 'data': LED_DEMO}, format='json', HTTP_X_FAN='fizika')
    assert r.data['fan'] == 'fizika'


@pytest.mark.parametrize('data', [
    {'parts': [{'id': 'x', 'type': 'reactor', 'x': 0, 'y': 0}], 'wires': []},
    {'parts': [{'id': 'b1', 'type': 'battery', 'x': 0, 'y': 0}], 'wires': [{'id': 'w', 'a': ['b1', 0], 'b': ['zz', 1]}]},
    {'parts': [{'id': f'p{i}', 'type': 'resistor', 'x': 0, 'y': 0} for i in range(151)], 'wires': []},
    {'parts': [{'id': 'b1', 'type': 'battery', 'x': 'far', 'y': 0}], 'wires': []},
    'not a drawing',
])
def test_a_broken_drawing_is_refused(as_user, teacher, data):
    r = as_user(teacher).post('/api/circuits/', {'title': 'x', 'data': data}, format='json')
    assert r.status_code == 400
    assert 'data' in r.data


def test_an_observer_only_reads(as_user, observer):
    api = as_user(observer)
    assert api.get('/api/circuits/').status_code == 200
    assert api.post('/api/circuits/', {'title': 'x', 'data': LED_DEMO}, format='json').status_code == 403
