import math
from decimal import Decimal
from django.db.models import Avg
from rest_framework.exceptions import ValidationError
from .currency import convert_usd_to_uah

def _extract_memory_info(specs):
    raw = specs.get('memory_type')
    if isinstance(raw, list) and len(raw) >= 2:
        return str(raw[0]).upper(), raw[1]
    if isinstance(raw, list) and len(raw) == 1:
        return str(raw[0]).upper(), None
    if isinstance(raw, str):
        return raw.upper(), None
    return None, None

def recalc_part_rat(part):
    avg_rating = part.reviews.aggregate(avg=Avg('rating'))['avg']
    part.rating = round(Decimal(str(avg_rating)), 2) if avg_rating else Decimal('0.00')
    part.save(update_fields=['rating'])

def calc_build_metr(items_data):
    total_price = Decimal('0.00')
    total_tdp = 0

    for item in items_data:
        part = item['part']
        qty = item.get('quantity', 1)
        total_price += part.price * qty
        tdp = part.specs.get('tdp_watts', 0)
        if isinstance(tdp, (int,float)):
            total_tdp += int(tdp) * qty

    recom_psu = math.ceil(total_tdp*1.2) if total_tdp > 0 else 0
    return total_price, total_tdp, recom_psu

def validate_build_compatibility(items_data):
    if not items_data:
        raise ValidationError({"items": ["build must include no less then 1 component"]})
    # check for dublicates
    seen_parts = set()
    cpus = []
    gpus = []
    mobos = []
    psus = []
    rams = []
    cases = []
    coolers = []

    for item in items_data:
        part = item['part']
        qty = item.get('quantity', 1)
        if part.id in seen_parts:
            raise ValidationError({
                "items": [f"Component '{part.title}' dublicated. change quantity instead"]
            })
        seen_parts.add(part.id)

        role = part.category.name.strip().lower()
        if role == 'cpu':
            cpus.append((part, qty))
        elif role == 'gpu':
            gpus.append((part, qty))
        elif role == 'motherboard':
            mobos.append((part, qty))
        elif role == 'ram':
            rams.append((part, qty))
        elif role == 'psu':
            psus.append((part, qty))
        elif role == 'case':
            cases.append((part, qty))
        elif role == 'cooler':
            coolers.append((part, qty))

    errors = []

    # qty of those components must be not more then 1
    if len(cpus) > 1 or (cpus and cpus[0][1] > 1):
        errors.append("in standart PC build must be no more then one CPU")
    if len(mobos) > 1 or (mobos and mobos[0][1] > 1):
        errors.append("in standart PC build must be no more then one MOTHERBOARD")
    if len(psus) > 1 or (psus and psus[0][1] > 1):
        errors.append("in standart PC build must be no more then one PSU")
    if len(cases) > 1 or (cases and cases[0][1] > 1):
        errors.append("in standart PC build must be no more then one CASE")
    if len(coolers) > 1 or (coolers and coolers[0][1] > 1):
        errors.append("in standart PC build must be no more then one CPU COOLER")
    cpu = cpus[0][0] if cpus else None
    mobo = mobos[0][0] if mobos else None
    psu = psus[0][0] if psus else None
    case = cases[0][0] if cases else None 
    cooler = coolers[0][0] if coolers else None 


    # socket (CPU-motherboard)
    if cpu and mobo:
        cpu_socket = cpu.specs.get('socket')
        mobo_socket = mobo.specs.get('socket')
        if cpu_socket and mobo_socket and str(cpu_socket).upper() != str(mobo_socket).upper():
            errors.append(f"compatibility error between CPU and motherboard (CPU: {cpu_socket}, motherboard: {mobo_socket})")

    # DDR compatibility
    if rams and mobo:
        mobo_mem_type, mobo_slots = _extract_memory_info(mobo.specs)
        tot_ram_st = 0 
        for ram, qty in rams:
            ram_mem_type, kit_sticks = _extract_memory_info(ram.specs)
            if mobo_mem_type  and ram_mem_type  and mobo_mem_type != ram_mem_type:
                errors.append(f"compatibility error between RAM ({ram_mem_type}) and RAM supported by motherboard ({mobo_mem_type})")
            if isinstance(kit_sticks, int):
                tot_ram_st += kit_sticks * qty
        if isinstance(mobo_slots, int) and tot_ram_st > mobo_slots:
            errors.append(f"too many RAM sticks: {tot_ram_st}, when motherboard supports: {mobo_slots}")


    # form-factor (case-motherboard)
    if case and mobo:
        mobo_ff = mobo.specs.get('form_factor')
        supported_ffs = case.specs.get('supported_motherboards')
        if mobo_ff and isinstance(supported_ffs, list):
            if mobo_ff not in supported_ffs:
                errors.append(f"selected motherboard form-factor ({mobo_ff}) not suits to the case selected (supported: {', '.join(supported_ffs)})")

    # power (+ 20% as reserve)
    _, total_tdp, recommended_psu = calc_build_metr(items_data)
    if psu:
        psu_wt = psu.specs.get('power_watts')
        if isinstance(psu_wt, (int,float)) and psu_wt < recommended_psu:
            errors.append(f"summary TDP of build: {total_tdp} wt, with additional reserve recommended PSU with power (at least): {recommended_psu}")

    # gpu length
    if case and gpus:
        max_gpu_len = case.specs.get('max_gpu_length_mm')
        if isinstance(max_gpu_len, (int, float)):
            for gpu, _ in gpus:
                gpu_len = gpu.specs.get('length_mm')
                if isinstance(gpu_len, (int, float)) and gpu_len > max_gpu_len:
                    errors.append(f"GPU too long: '{gpu.title}' ({gpu_len} mm) exceeds case max GPU length ({max_gpu_len} mm)")

    # cooler height/socket/tdp
    if cooler:
        if cpu:
            cpu_sock = cpu.specs.get('socket')
            supp_sock = cooler.specs.get('supported_sockets')
            if cpu_sock and isinstance(supp_sock, list) and cpu_sock not in supp_sock:
                errors.append(f"picked cooler supported sockets ({', '.join(supp_sock)}) doesn't fits to CPU socket ({cpu_sock})")
            cpu_tdp = cpu.specs.get('tdp_watts')
            cooler_max_tdp = cooler.specs.get('max_tdp_watts')
            if isinstance(cpu_tdp, (int,float)) and isinstance(cooler_max_tdp, (int,float)):
                if cooler_max_tdp < cpu_tdp:
                    errors.append(f"choosed CPU TDP ({cpu_tdp}) is above of max TDP of cooler {cooler_max_tdp}. choose cooler with greater effective TDP")

        if case:
            cooler_height = cooler.specs.get('height_mm')
            case_max_cool_h = case.specs.get('max_cooler_height_mm')
            if isinstance(cooler_height, (int,float)) and isinstance(case_max_cool_h, (int,float)):
                if cooler_height > case_max_cool_h:
                    errors.append(f"picked cooler height ({cooler_height} mm) is not fit to picked case (max supported cooler height: {case_max_cool_h} mm)")

    if errors:
        raise ValidationError({"compatibility": errors})


def _collect_compatibility_errors(items_data):
    try:
        validate_build_compatibility(items_data)
        return []
    except ValidationError as exc:
        errors = []
        for messages in exc.detail.values():
            for msg in messages:
                errors.append(str(msg))
        return errors


def check_build_compatibility(items_data):
    total_price, total_tdp, recommended_psu = calc_build_metr(items_data)
    errors = _collect_compatibility_errors(items_data)

    return {
        'is_compatible': len(errors) == 0,
        'errors': errors,
        'total_price': total_price,
        'total_price_uah': convert_usd_to_uah(total_price),
        'total_tdp': total_tdp,
        'recommended_psu_watts': recommended_psu,
    }


def get_compatible_parts(selected_items, candidates_queryset):
    single_slot_roles = {'cpu', 'motherboard', 'psu', 'case', 'cooler'}
    candidates = list(candidates_queryset)
    if not candidates:
        return []

    target_role = candidates[0].category.name.strip().lower()
    is_single_slot = target_role in single_slot_roles

    if is_single_slot:
        selected_ids = {item['part'].id for item in selected_items}
        candidates = [part for part in candidates if part.id not in selected_ids]
        base_items = [
            item for item in selected_items
            if item['part'].category.name.strip().lower() != target_role
        ]
    else:
        base_items = list(selected_items)

    base_errors = set(_collect_compatibility_errors(base_items)) if base_items else set()

    compatible_parts = []
    for candidate in candidates:
        if not is_single_slot and any(item['part'].id == candidate.id for item in base_items):
            test_items = [
                {
                    'part': item['part'],
                    'quantity': item.get('quantity', 1) + (1 if item['part'].id == candidate.id else 0),
                }
                for item in base_items
            ]
        else:
            test_items = base_items + [{'part': candidate, 'quantity': 1}]

        candidate_errors = _collect_compatibility_errors(test_items)
        new_errors = [err for err in candidate_errors if err not in base_errors]
        if not new_errors:
            compatible_parts.append(candidate)

    return compatible_parts
