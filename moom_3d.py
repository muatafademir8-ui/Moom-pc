"""
MOOM 9.5 - Python 3D remake prototype
Requires: pip install ursina
Run: python moom_3d.py

Inspired by the supplied PSP C source: first-person exploration, 36 stages,
seven weapon slots, enemy types, pickups, health/ammo HUD and level progression.
This is a fresh Python implementation; the original PSP GU renderer/assets are
not directly portable to Python.
"""
from ursina import *
from ursina.prefabs.first_person_controller import FirstPersonController
from random import Random
import math

app = Ursina(title="MOOM 9.5 | Python 3D", borderless=False)
window.color = color.rgb(8, 12, 18)
window.fps_counter.enabled = True
window.exit_button.visible = False
window.vsync = True

randomizer = Random(950)
STAGE_COUNT = 36
WEAPONS = [
    ("SHOTGUN", 8, 0.62, 72, 8),
    ("DUAL PISTOLS", 24, 0.20, 27, 1),
    ("M249", 120, 0.085, 19, 1),
    ("CROWBAR", 0, 0.42, 55, 0),
    ("GRENADE LAUNCHER", 6, 0.85, 110, 5),
    ("AK-47", 30, 0.105, 26, 1),
    ("SNIPER", 5, 0.92, 190, 8),
]
THEMES = [
    ("DARK FOREST", color.rgb(36, 61, 48), color.rgb(92, 116, 91)),
    ("ABANDONED FACILITY", color.rgb(47, 53, 62), color.rgb(112, 122, 130)),
    ("MILITARY AIRFIELD", color.rgb(58, 62, 59), color.rgb(139, 132, 111)),
    ("UNDERGROUND", color.rgb(35, 38, 45), color.rgb(82, 89, 100)),
    ("CORD COMPOUND", color.rgb(58, 49, 43), color.rgb(135, 105, 78)),
]

player = None
world_entities = []
enemies = []
pickups = []
stage = 0
health = 100
ammo = 24
kills = 0
weapon_index = 0
fire_cooldown = 0
game_state = "menu"
stage_label = None
hud = {}
weapon_root = None
muzzle_flash = None
damage_overlay = None
message_timer = 0
stage_rng = Random(1)

def mat(col, rough=0.85, metallic=0.0):
    # Ursina's lit shader gives surfaces useful depth under the scene lights.
    return Entity(model='cube', color=col, collider=None,
                  shader=lit_with_shadows_shader)

def clear_world():
    global world_entities, enemies, pickups
    for e in world_entities + enemies + pickups:
        if e and e.enabled:
            destroy(e)
    world_entities, enemies, pickups = [], [], []

def add_box(pos, scale, col, name="prop", collider=True):
    e = Entity(model='cube', position=pos, scale=scale, color=col,
               shader=lit_with_shadows_shader,
               collider='box' if collider else None)
    e.name = name
    world_entities.append(e)
    return e

def make_tree(x, z, scale=1.0):
    trunk = Entity(model='cylinder', position=(x, 1.35*scale, z),
                   scale=(0.34*scale, 2.7*scale, 0.34*scale),
                   color=color.rgb(75, 52, 35), shader=lit_with_shadows_shader,
                   collider='box')
    crown = Entity(model='sphere', position=(x, 3.0*scale, z),
                   scale=(2.0*scale, 2.5*scale, 2.0*scale),
                   color=color.rgb(35, 67, 43), shader=lit_with_shadows_shader)
    world_entities.extend([trunk, crown])

def make_enemy(x, z, kind=0):
    palette = [color.rgb(105, 126, 82), color.rgb(151, 69, 49), color.rgb(93, 62, 112)]
    base = palette[kind]
    root = Entity(position=(x, 0, z), name="enemy")
    torso = Entity(parent=root, model='capsule', position=(0, 1.15, 0),
                   scale=(0.72, 1.15, 0.48), color=base,
                   shader=lit_with_shadows_shader)
    head = Entity(parent=root, model='sphere', position=(0, 2.0, 0),
                  scale=(0.48, 0.48, 0.45), color=color.rgb(151, 145, 117),
                  shader=lit_with_shadows_shader)
    eye_col = color.rgb(255, 48, 20) if kind != 2 else color.lime
    for side in [-1, 1]:
        Entity(parent=root, model='sphere', position=(side*.13, 2.04, -.205),
               scale=(.075, .075, .045), color=eye_col, unlit=True)
    for side in [-1, 1]:
        Entity(parent=root, model='capsule', position=(side*.48, 1.18, 0),
               rotation_z=side*18, scale=(.22, .8, .22), color=base,
               shader=lit_with_shadows_shader)
        Entity(parent=root, model='capsule', position=(side*.2, .38, 0),
               scale=(.25, .8, .25), color=color.rgb(48, 45, 42),
               shader=lit_with_shadows_shader)
    root.health = [60, 40, 220][kind]
    root.kind = kind
    root.speed = [1.15, 1.55, .62][kind]
    root.attack_timer = 0
    root.collider = BoxCollider(root, center=(0, 1, 0), size=(1.0, 2.2, .8))
    enemies.append(root)
    return root

def add_pickup(x, z, kind):
    c = color.azure if kind == "ammo" else color.lime
    e = Entity(model='cube' if kind == "ammo" else 'cross',
               position=(x, .45, z), scale=(.48, .48, .48),
               color=c, shader=lit_with_shadows_shader,
               rotation=(0, 25, 0), collider='box')
    e.kind = kind
    pickups.append(e)

def build_stage(index):
    global stage_rng, player
    clear_world()
    stage_rng = Random(950 + index * 77)
    theme_name, floor_col, wall_col = THEMES[index % len(THEMES)]
    outdoor = index % 5 in (0, 2)
    # Open outdoor arenas and enclosed industrial corridors alternate.
    ground = Entity(model='plane', scale=(52, 1, 52), position=(0, 0, 0),
                    color=floor_col, texture='white_cube',
                    texture_scale=(26, 26), shader=lit_with_shadows_shader,
                    collider='box')
    world_entities.append(ground)
    # Perimeter and layered structural details.
    for x in (-25, 25):
        add_box((x, 3, 0), (1.2, 6, 52), wall_col, "perimeter")
    for z in (-25, 25):
        add_box((0, 3, z), (52, 6, 1.2), wall_col, "perimeter")
    if not outdoor:
        for x in range(-20, 21, 10):
            add_box((x, 7, 0), (0.35, .4, 48), color.rgb(72, 77, 84), "beam", False)
        for z in range(-20, 21, 10):
            add_box((0, 7, z), (48, .4, .35), color.rgb(72, 77, 84), "beam", False)
    # Scatter cover, wreckage, containers and lamps.
    for i in range(28):
        x, z = stage_rng.uniform(-20, 20), stage_rng.uniform(-20, 20)
        if abs(x) < 4 and abs(z) < 5:
            continue
        if outdoor and i % 3 == 0:
            make_tree(x, z, stage_rng.uniform(.75, 1.25))
        else:
            dims = (stage_rng.uniform(1.2, 3.2), stage_rng.uniform(.7, 2.5),
                    stage_rng.uniform(1.2, 3.2))
            col = color.rgb(stage_rng.randint(48, 100), stage_rng.randint(48, 100),
                            stage_rng.randint(48, 100))
            add_box((x, dims[1]/2, z), dims, col, "cover")
    for i in range(12):
        x, z = stage_rng.uniform(-21, 21), stage_rng.uniform(-21, 21)
        lamp = Entity(model='cube', position=(x, 5.6, z), scale=(.22, .12, .22),
                      color=color.rgb(255, 206, 139), unlit=True)
        PointLight(parent=lamp, color=color.rgb(255, 177, 105))
        world_entities.append(lamp)
    # Spawn player and enemy squad.
    if player:
        player.position = (0, 2, -17)
        player.rotation_y = 0
    for i in range(min(8 + index // 2, 22)):
        x, z = stage_rng.uniform(-19, 19), stage_rng.uniform(-13, 20)
        if abs(x) < 3 and z < -10:
            x += 7
        kind = 2 if i == 0 and index % 6 == 5 else (1 if i % 4 == 0 else 0)
        make_enemy(x, z, kind)
    for i in range(4):
        x, z = stage_rng.uniform(-17, 17), stage_rng.uniform(-17, 17)
        add_pickup(x, z, "health" if i % 2 == 0 else "ammo")
    if player:
        player.enabled = True
    hud["stage"].text = f"STAGE {index+1:02d}/{STAGE_COUNT}  |  {theme_name}"
    show_message(f"{theme_name}  —  ELIMINATE ALL HOSTILES", 3)

def make_weapon():
    global weapon_root, muzzle_flash
    if weapon_root:
        destroy(weapon_root)
    weapon_root = Entity(parent=camera, position=(.48, -.38, .85),
                         rotation=(0, 0, 0))
    gun_col = color.rgb(38, 42, 43)
    # A detailed procedural first-person weapon silhouette.
    Entity(parent=weapon_root, model='cube', position=(0, 0, 0),
           scale=(.22, .22, .68), color=gun_col, shader=lit_with_shadows_shader)
    Entity(parent=weapon_root, model='cube', position=(0, -.14, .10),
           scale=(.19, .25, .25), color=color.rgb(65, 54, 43),
           shader=lit_with_shadows_shader)
    Entity(parent=weapon_root, model='cylinder', position=(0, .015, .43),
           rotation_x=90, scale=(.055, .58, .055), color=color.rgb(20, 23, 25),
           shader=lit_with_shadows_shader)
    Entity(parent=weapon_root, model='cube', position=(0, .14, -.10),
           scale=(.12, .07, .26), color=color.rgb(74, 78, 77),
           shader=lit_with_shadows_shader)
    Entity(parent=weapon_root, model='cube', position=(0, -.28, -.03),
           scale=(.14, .24, .16), rotation_x=-12, color=color.rgb(67, 48, 36),
           shader=lit_with_shadows_shader)
    muzzle_flash = Entity(parent=weapon_root, model='sphere',
                          position=(0, 0, .78), scale=.23,
                          color=color.rgb(255, 190, 70), unlit=True,
                          enabled=False)

def set_weapon(i):
    global weapon_index, ammo
    weapon_index = i % len(WEAPONS)
    hud["weapon"].text = WEAPONS[weapon_index][0]
    make_weapon()

def show_message(msg, duration=2):
    global message_timer
    hud["message"].text = msg
    message_timer = duration

def begin_stage(i):
    global stage, health, ammo, kills, game_state
    stage = i % STAGE_COUNT
    health, ammo, kills = 100, WEAPONS[0][1], 0
    game_state = "playing"
    menu.enabled = False
    build_stage(stage)
    set_weapon(0)
    mouse.locked = True
    refresh_hud()

def refresh_hud():
    hud["health"].text = f"HEALTH  {health:03d}"
    hud["ammo"].text = f"AMMO  {ammo:03d}"
    hud["kills"].text = f"HOSTILES  {kills}/{len(enemies)}"

def make_hud():
    hud["stage"] = Text("", position=(-.86, .46), scale=1.0, color=color.white)
    hud["health"] = Text("", position=(-.86, -.43), scale=1.2, color=color.lime)
    hud["ammo"] = Text("", position=(.62, -.43), scale=1.2, color=color.white)
    hud["kills"] = Text("", position=(.62, .46), scale=.9, color=color.azure)
    hud["weapon"] = Text("", position=(.68, -.36), scale=.8, color=color.rgb(235, 195, 110))
    hud["message"] = Text("", origin=(0, 0), position=(0, .34), scale=1.25,
                          color=color.rgb(255, 220, 155), background=True)
    hud["cross"] = Text("+", origin=(0, 0), scale=1.3, color=color.rgba(255,255,255,190))
    hud["controls"] = Text("WASD move  |  MOUSE look  |  LMB fire  |  Q change weapon  |  ESC pause",
                           position=(-.86, -.48), scale=.62, color=color.rgba(210,220,230,170))

def fire():
    global ammo, health, kills, fire_cooldown
    if game_state != "playing" or fire_cooldown > 0:
        return
    name, capacity, delay, damage, pellets = WEAPONS[weapon_index]
    if weapon_index == 3:
        # Crowbar: short-range melee hit.
        target = min(enemies, key=lambda e: distance(player, e), default=None)
        if target and distance(player, target) < 3.0:
            target.health -= damage
            if target.health <= 0:
                destroy(target); enemies.remove(target); kills += 1
        fire_cooldown = delay
    else:
        if ammo <= 0:
            show_message("OUT OF AMMO — FIND SUPPLIES", 1.2)
            return
        ammo -= 1
        fire_cooldown = delay
        muzzle_flash.enabled = True
        invoke(setattr, muzzle_flash, 'enabled', False, delay=.055)
        for _ in range(pellets):
            hit = raycast(camera.world_position, camera.forward, distance=45,
                          ignore=[player, weapon_root], debug=False)
            if hit.hit and hit.entity in enemies:
                target = hit.entity
                target.health -= damage / max(1, pellets) if weapon_index == 0 else damage
                if target.health <= 0:
                    if target in enemies:
                        enemies.remove(target)
                    destroy(target)
                    kills += 1
    refresh_hud()

def input(key):
    global game_state, health, ammo
    if key == 'escape':
        if game_state == "playing":
            game_state = "paused"
            mouse.locked = False
            pause_panel.enabled = True
        elif game_state == "paused":
            game_state = "playing"
            mouse.locked = True
            pause_panel.enabled = False
        return
    if game_state == "menu":
        if key == 'enter':
            begin_stage(0)
        return
    if game_state == "paused":
        if key == 'enter':
            game_state = "playing"
            mouse.locked = True
            pause_panel.enabled = False
        return
    if game_state in ("complete", "dead"):
        if key == 'enter':
            begin_stage(stage + 1 if game_state == "complete" else stage)
        return
    if game_state != "playing":
        return
    if key == 'left mouse down':
        fire()
    elif key == 'q':
        set_weapon(weapon_index + 1)
    elif key == 'r':
        ammo = WEAPONS[weapon_index][1]
        refresh_hud()
    elif key == 'e':
        # Quick-use health kit, if one is close enough.
        for p in pickups[:]:
            if p.kind == "health" and distance(player, p) < 2.2:
                health = min(100, health + 35)
                pickups.remove(p); destroy(p); refresh_hud()
                break

def update():
    global fire_cooldown, health, game_state, message_timer
    if game_state in ("complete", "dead"):
        return
    if game_state != "playing":
        return
    dt = time.dt
    fire_cooldown = max(0, fire_cooldown - dt)
    if weapon_root:
        weapon_root.position = Vec3(.48 + math.sin(time.time()*7)*.008,
                                    -.38 + abs(math.sin(time.time()*8))*.012,
                                    .85)
    # Enemy pursuit and contact damage.
    for enemy in enemies[:]:
        delta = player.position - enemy.position
        delta.y = 0
        d = delta.length()
        if d > 1.55:
            enemy.position += delta.normalized() * enemy.speed * dt
            enemy.look_at(Vec3(player.x, enemy.y, player.z))
        else:
            enemy.attack_timer -= dt
            if enemy.attack_timer <= 0:
                health = max(0, health - (12 if enemy.kind != 2 else 22))
                enemy.attack_timer = 1.0
                damage_overlay.alpha = .28
                invoke(setattr, damage_overlay, 'alpha', 0, delay=.18)
                refresh_hud()
                if health <= 0:
                    game_state = "dead"
                    mouse.locked = False
                    show_message("YOU DIED  —  PRESS ENTER TO RETRY", 999)
    for p in pickups[:]:
        p.rotation_y += 55 * dt
        if distance(player, p) < 1.6:
            if p.kind == "health":
                health = min(100, health + 30)
            else:
                ammo += 18
            pickups.remove(p); destroy(p); refresh_hud()
    if message_timer > 0:
        message_timer -= dt
        if message_timer <= 0:
            hud["message"].text = ""
    if not enemies and game_state == "playing":
        game_state = "complete"
        mouse.locked = False
        show_message("AREA SECURE  —  PRESS ENTER FOR NEXT STAGE", 999)

# Atmosphere: sky, fog, shadows and warm/cool mixed lighting.
Sky(color=color.rgb(70, 92, 112))
scene.fog_color = color.rgb(72, 83, 91)
scene.fog_density = .012
sun = DirectionalLight()
sun.rotation = (48, -35, 25)
sun.shadows = True
AmbientLight(color=color.rgb(105, 118, 135))

player = FirstPersonController(position=(0, 2, -17), speed=5.4,
                               jump_height=1.3, gravity=1.0)
player.cursor.visible = False
player.mouse_sensitivity = Vec2(38, 38)
player.collider = BoxCollider(player, Vec3(0, 1, 0), Vec3(.8, 2, .8))
player.enabled = False

make_hud()
damage_overlay = Entity(parent=camera.ui, model='quad', scale=(2, 2),
                        color=color.rgba(180, 0, 0, 0), z=1)
menu = Entity(parent=camera.ui)
Panel = Entity(parent=menu, model='quad', scale=(1.05, .72),
               color=color.rgba(5, 9, 14, 235))
Text("MOOM 9.5", parent=menu, y=.20, scale=3.2, origin=(0,0),
     color=color.rgb(220, 225, 218))
Text("TACTICAL SURVIVAL  |  36 STAGES", parent=menu, y=.08,
     scale=1.05, origin=(0,0), color=color.rgb(160, 184, 174))
Text("PRESS ENTER TO DEPLOY", parent=menu, y=-.17,
     scale=1.35, origin=(0,0), color=color.rgb(255, 205, 120))
Text("WASD move  •  Mouse aim  •  Left click fire  •  Q weapon",
     parent=menu, y=-.29, scale=.75, origin=(0,0),
     color=color.rgb(190, 200, 210))
pause_panel = Entity(parent=camera.ui, enabled=False)
Entity(parent=pause_panel, model='quad', scale=(.8, .32),
       color=color.rgba(5, 8, 12, 220))
Text("PAUSED\nPRESS ENTER TO RESUME", parent=pause_panel,
     origin=(0,0), scale=1.6, color=color.white)

# Keep HUD hidden behind title screen until play starts.
for v in hud.values():
    v.enabled = False

def begin_stage(i):
    global stage, health, ammo, kills, game_state
    stage = i % STAGE_COUNT
    health, ammo, kills = 100, WEAPONS[0][1], 0
    game_state = "playing"
    menu.enabled = False
    for v in hud.values():
        v.enabled = True
    build_stage(stage)
    set_weapon(0)
    mouse.locked = True
    refresh_hud()

def update_ui_state():
    if game_state == "menu":
        menu.enabled = True
    if game_state in ("complete", "dead"):
        player.enabled = False
    elif game_state == "playing":
        player.enabled = True

app.run()
