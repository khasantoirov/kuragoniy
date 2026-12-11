import json
import math

from rest_framework import serializers

from .models import Circuit

# what a drawing may hold (frontend features/circuits/model.ts PARTS)
PART_TYPES = {
    'battery', 'switch', 'resistor', 'lamp', 'led', 'ammeter', 'voltmeter',
    'button', 'motor', 'buzzer', 'capacitor',  # 2026-12-11, 3rd step
}
MAX_PARTS = 150
MAX_WIRES = 300
MAX_BYTES = 100_000
COORD = 100_000


def _num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise serializers.ValidationError("Sxemada noto'g'ri son bor.")
    return max(lo, min(hi, v))


def clean_data(value):
    """The drawing, checked: known part types only, sane numbers, wires
    between existing parts, and a size cap. Unknown keys are dropped."""
    if not isinstance(value, dict):
        raise serializers.ValidationError("Sxema noto'g'ri.")
    parts, wires = value.get('parts', []), value.get('wires', [])
    if not isinstance(parts, list) or not isinstance(wires, list):
        raise serializers.ValidationError("Sxema noto'g'ri.")
    if len(parts) > MAX_PARTS:
        raise serializers.ValidationError(f"Bitta sxemada {MAX_PARTS} tadan ko'p qism bo'lmaydi.")
    if len(wires) > MAX_WIRES:
        raise serializers.ValidationError(f"Bitta sxemada {MAX_WIRES} tadan ko'p sim bo'lmaydi.")
    out_parts, ids = [], set()
    for p in parts:
        if not isinstance(p, dict) or p.get('type') not in PART_TYPES:
            raise serializers.ValidationError("Sxemada noma'lum qism bor.")
        pid = str(p.get('id', ''))[:24]
        if not pid or pid in ids:
            raise serializers.ValidationError("Sxemadagi qismlar raqami takrorlangan.")
        ids.add(pid)
        props = p.get('props') or {}
        if not isinstance(props, dict):
            raise serializers.ValidationError("Sxema noto'g'ri.")
        clean_props = {}
        for k, v in list(props.items())[:8]:
            k = str(k)[:16]
            if isinstance(v, bool) or v is None:
                clean_props[k] = bool(v)
            elif isinstance(v, (int, float)):
                clean_props[k] = _num(v, -1e7, 1e7)
            else:
                clean_props[k] = str(v)[:24]
        rot = p.get('rot', 0)
        out_parts.append({
            'id': pid, 'type': p['type'],
            'x': _num(p.get('x', 0), -COORD, COORD), 'y': _num(p.get('y', 0), -COORD, COORD),
            'rot': rot if rot in (0, 90, 180, 270) else 0,
            'props': clean_props,
        })
    out_wires = []
    for w in wires:
        if not isinstance(w, dict):
            raise serializers.ValidationError("Sxema noto'g'ri.")
        ends = []
        for end in (w.get('a'), w.get('b')):
            if not (isinstance(end, list) and len(end) == 2 and str(end[0]) in ids and end[1] in (0, 1)):
                raise serializers.ValidationError("Sxemadagi sim mavjud bo'lmagan qismga ulangan.")
            ends.append([str(end[0]), end[1]])
        out_wires.append({'id': str(w.get('id', ''))[:24], 'a': ends[0], 'b': ends[1]})
    data = {'v': 1, 'parts': out_parts, 'wires': out_wires}
    if len(json.dumps(data)) > MAX_BYTES:
        raise serializers.ValidationError("Sxema juda katta.")
    return data


class CircuitSerializer(serializers.ModelSerializer):
    owner = serializers.SerializerMethodField()
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Circuit
        fields = ['id', 'title', 'fan', 'data', 'shared', 'owner', 'mine', 'copied_from', 'created_at', 'updated_at']
        read_only_fields = ['fan', 'owner', 'mine', 'copied_from', 'created_at', 'updated_at']

    def validate_title(self, value):
        value = ' '.join(str(value).split())[:120]
        if not value:
            raise serializers.ValidationError('Sxema nomini yozing.')
        return value

    def validate_data(self, value):
        return clean_data(value)

    def get_owner(self, obj):
        return {'id': obj.owner_id, 'name': obj.owner.name}

    def get_mine(self, obj):
        request = self.context.get('request')
        return bool(request and obj.owner_id == request.user.id)
