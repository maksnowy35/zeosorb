import numpy as np
import pytest

from app.core import cycle

FAST = cycle.BedSpec(cells=8)


def ten_steps():
    return cycle.steps_from_table(cycle.presets()["two_bed_10_step"]["steps"])


@pytest.fixture(scope="module")
def ten_result():
    return cycle.run(FAST, cycle.Plant(), ten_steps(), max_cycles=14)


def test_presets_load():
    p = cycle.presets()
    assert len(p["two_bed_10_step"]["steps"]) == 10
    s = ten_steps()
    assert s[0].setpoint == pytest.approx(cycle.from_barg(1.0))
    assert s[4].setpoint is None and s[4].purge_pressure == pytest.approx(cycle.from_barg(4.0))


def test_reaches_cyclic_steady_state(ten_result):
    assert ten_result["css"]
    assert ten_result["convergence"][-1] < 2e-3


def test_mass_balance_closes(ten_result):
    assert ten_result["kpi"]["mass_balance_error"] < 2e-3


def test_cycle_time_is_sum_of_steps(ten_result):
    assert ten_result["kpi"]["cycle_time_h"] * 3600 == pytest.approx(sum(s.duration for s in ten_steps()))


def test_product_is_enriched_in_weak_component(ten_result):
    k = ten_result["kpi"]
    assert k["weak"] == "R125" and k["strong"] == "R32"
    assert k["product_purity"] > 0.5          # feed is 50 %
    assert k["extract_purity"] > 0.5


def test_unreachable_vacuum_setpoint_is_reported(ten_result):
    text = " ".join(f["text"] for f in ten_result["findings"])
    assert "-0.95" in text and "vacuum source" in text


def test_evacuation_stops_at_vacuum_floor():
    plant = cycle.Plant(vacuum_ultimate=0.3e5)
    res = cycle.run(FAST, plant, ten_steps(), max_cycles=2)
    p_min = min(min(res["series"][b]["P"]) for b in ("A", "B"))
    assert p_min > 0.3e5 - 500


def test_controller_holds_fill_at_setpoint():
    steps = [cycle.Step("fill", 7200, "fill", "idle", "A", ">", cycle.from_barg(0.5))]
    res = cycle.run(FAST, cycle.Plant(feed_flow=20), steps, max_cycles=1)
    p_end = res["steps"][0]["beds"]["A"]["P_end"]
    assert cycle.barg(p_end) == pytest.approx(0.5, abs=0.03)


def test_transition_semantics_ends_step_at_setpoint():
    steps = [cycle.Step("fill", 7200, "fill", "idle", "A", ">", cycle.from_barg(0.5)),
             cycle.Step("hold", 100, "idle", "idle")]
    res = cycle.run(FAST, cycle.Plant(feed_flow=20), steps, semantics="transition", max_cycles=1)
    s = res["steps"][0]
    assert s["ended_by"] == "setpoint"
    assert s["duration"] < 7200
    assert cycle.barg(s["beds"]["A"]["P_end"]) == pytest.approx(0.5, abs=0.01)


def test_immediate_end_is_detected():
    steps = [cycle.Step("evacuate", 3000, "evacuate", "idle", "A", "<", cycle.from_barg(-0.88)),
             cycle.Step("again", 3000, "evacuate", "idle", "A", "<", cycle.from_barg(-0.85))]
    res = cycle.run(FAST, cycle.Plant(), steps, semantics="transition", max_cycles=1)
    assert res["steps"][0]["ended_by"] == "setpoint"
    assert res["steps"][1]["ended_by"] == "immediate"
    assert any("ends the moment it starts" in f["text"] for f in res["findings"])


def test_shared_feed_goes_to_the_bed_at_lower_pressure():
    steps = [cycle.Step("both", 600, "fill", "adsorb")]
    plant = cycle.Plant()
    bed = cycle.Bed(FAST, plant)
    fa, fb = bed.feed_header([np.array([0.3e5]), np.array([2.4e5])], [None, None])
    assert fa[0] > 5 * fb[0]
    assert fa[0] + fb[0] <= bed.n_feed * 1.0001
    res = cycle.run(FAST, plant, steps, max_cycles=1)
    assert res["kpi"]["mass_balance_error"] < 2e-3


def test_hotter_jacket_desorbs_more():
    small = dict(feed_flow=1.0, product_flow=0.25, vacuum_speed=2.0, purge_flow=0.03)
    cold = cycle.Plant(**small, jacket={"fill": 373.15, "adsorb": 373.15, "blowdown": 373.15, "evacuate": 373.15,
                                        "purge": 373.15, "idle": None})
    hot = cycle.Plant(**small)
    thin = cycle.BedSpec(cells=8, diameter=0.05, height=0.5)
    r_cold = cycle.run(thin, cold, ten_steps(), max_cycles=3)
    r_hot = cycle.run(thin, hot, ten_steps(), max_cycles=3)
    q_cold = r_cold["steps"][-1]["beds"]["A"]["q_end"]
    q_hot = r_hot["steps"][-1]["beds"]["A"]["q_end"]
    assert sum(q_hot) < sum(q_cold)


def test_thermal_time_constant_scales_with_diameter():
    small = cycle.Bed(cycle.BedSpec(diameter=0.05), cycle.Plant())
    big = cycle.Bed(cycle.BedSpec(diameter=0.5), cycle.Plant())
    assert big.thermal_time_constant > 10 * small.thermal_time_constant


def test_bed_uses_corrected_structure_and_grain_kinetics():
    from app.core import materials

    bed = cycle.Bed(FAST, cycle.Plant())
    zeo = materials.zeolites()[FAST.zeolite]
    # gas between the grains + in their macropores, not the thesis total voidage
    assert bed.eps == pytest.approx(zeo.interparticle_voidage + (1 - zeo.interparticle_voidage) * zeo.macroporosity)
    assert bed.tau == zeo.tortuosity
    # LDF time constant of the grains at the thesis point: minutes, not seconds
    y = bed.initial(373.15, 0.8e5 + 1e5)
    k = bed.ldf_coefficients(y)
    assert 30 < 1 / k.max() < 3000


def test_uniform_pressure_holds_for_the_default_cycle(ten_result):
    assert 0 < ten_result["kpi"]["dp_rel_max"] < cycle.DP_REL_LIMIT
    assert ten_result["kpi"]["lift_max"] < cycle.LIFT_LIMIT
    assert "Ergun" not in " ".join(f["text"] for f in ten_result["findings"])


def test_grains_lift_only_when_gas_goes_up():
    steps = [cycle.Step("fill", 600, "fill", "idle"), cycle.Step("evacuate", 600, "evacuate", "idle")]
    res = cycle.run(FAST, cycle.Plant(), steps, max_cycles=1)
    fill, evac = (s["beds"]["A"] for s in res["steps"])
    assert fill["lift_max"] == 0 and fill["dp_max"] > 0
    assert evac["lift_max"] > 0


def test_narrow_bed_on_a_big_pump_is_flagged():
    steps = [cycle.Step("fill", 1800, "fill", "idle"), cycle.Step("evacuate", 1800, "evacuate", "idle")]
    plant = cycle.Plant(vacuum_speed=200.0, vacuum_max_flow=200.0)
    res = cycle.run(cycle.BedSpec(cells=8, diameter=0.05, height=2.0), plant, steps, max_cycles=1)
    text = " ".join(f["text"] for f in res["findings"])
    assert "Ergun" in text and "lifts the grains" in text


def test_single_refrigerant_cycle():
    res = cycle.run(FAST, cycle.Plant(feed={"R32": 1.0}), ten_steps(), max_cycles=2)
    assert res["components"] == ["R32"]
    assert res["kpi"]["feed_kg"] > 0 and res["kpi"]["mass_balance_error"] < 5e-3
    assert "product_purity" not in res["kpi"]


def test_idle_bed_keeps_a_physical_pressure():
    res = cycle.run(FAST, cycle.Plant(), [cycle.Step("wait", 3600, "idle", "idle")], max_cycles=3)
    assert min(res["series"]["A"]["P"]) > 0.05e5
    assert res["kpi"]["mass_balance_error"] < 1e-3


def test_purge_gas_is_not_counted_as_recovered():
    # hardly any R125 in the feed, but the purge is pure R125
    res = cycle.run(FAST, cycle.Plant(feed={"R32": 0.999, "R125": 0.001}), ten_steps(), max_cycles=3)
    assert 0 <= res["kpi"]["product_recovery"] <= 1
