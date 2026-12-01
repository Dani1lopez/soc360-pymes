import {
  BoxGeometry,
  BufferGeometry,
  Color,
  DoubleSide,
  EdgesGeometry,
  Float32BufferAttribute,
  Group,
  LineBasicMaterial,
  LineDashedMaterial,
  LineSegments,
  Line,
  Mesh,
  MeshBasicMaterial,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  Vector3,
  WebGLRenderer,
  type Material,
} from "three";
import { inspectionFrameAt, RUN_MS, type InspectionFrame } from "./inspection-timeline";
import {
  BUILDING,
  FINDING_ANCHORS,
  FRONT_WINDOWS,
  RAIL_Z,
  SIDE_WINDOWS,
  TRACK,
  WINDOW,
} from "./office-layout";

const INK = new Color("#14504a");
const PAPER = new Color("#eef1ec");
const PAPER_SHADE = new Color("#d7dfd8");
const PAPER_TOP = new Color("#f7f9f6");
const GROUND = new Color("#e3e8e2");
const CARBON = new Color("#f2b8c6");
const DEFECT = new Color("#b42318");

const ANCHORS: Record<number, Vector3> = Object.fromEntries(
  Object.entries(FINDING_ANCHORS).map(([id, point]) => [id, new Vector3(...point)]),
);

export type OfficeSceneOptions = {
  /** Called whenever the visible station, revealed findings or stamp change. */
  onFrame: (frame: InspectionFrame) => void;
  /** Called once if the GPU rejects a shader, so the page can show the static drawing. */
  onError: () => void;
  /** Absolutely positioned pin elements keyed by finding id. */
  pins: ReadonlyMap<number, HTMLElement>;
};

/** Playback controls the hero can drive while the scene is mounted. */
export type SceneControls = {
  /** Jump to the resting, fully inspected frame. */
  finish: () => void;
  /** Start the inspection again from the first frame. */
  replay: () => void;
};

export type OfficeScene = SceneControls & { dispose: () => void };

function outlined(geometry: BufferGeometry, faces: Material | Material[], group: Group) {
  const mesh = new Mesh(geometry, faces);
  const edges = new LineSegments(
    new EdgesGeometry(geometry),
    new LineBasicMaterial({ color: INK }),
  );
  mesh.add(edges);
  group.add(mesh);
  return mesh;
}

function windowFrame(width: number, height: number) {
  const w = width / 2;
  const h = height / 2;
  const geometry = new BufferGeometry();
  geometry.setAttribute(
    "position",
    new Float32BufferAttribute([-w, -h, 0, w, -h, 0, w, h, 0, -w, h, 0, -w, -h, 0], 3),
  );
  return new Line(geometry, new LineBasicMaterial({ color: INK }));
}

function buildOffice() {
  const office = new Group();
  // Box material order: +x, -x, +y, -y, +z, -z.
  const faces = [PAPER_SHADE, PAPER_SHADE, PAPER_TOP, PAPER, PAPER, PAPER].map(
    (color) => new MeshBasicMaterial({ color }),
  );
  const body = outlined(
    new BoxGeometry(BUILDING.width, BUILDING.height, BUILDING.depth),
    faces,
    office,
  );
  body.position.y = BUILDING.height / 2;

  const front = BUILDING.depth / 2 + 0.005;
  for (const [x, y] of FRONT_WINDOWS) {
    const pane = windowFrame(WINDOW.width, WINDOW.height);
    pane.position.set(x, y, front);
    office.add(pane);
  }
  const door = new Mesh(
    new PlaneGeometry(0.5, 0.8),
    new MeshBasicMaterial({ color: INK, transparent: true, opacity: 0.18 }),
  );
  door.position.set(0.35, 0.4, front);
  door.add(windowFrame(0.5, 0.8));
  office.add(door);

  const side = BUILDING.width / 2 + 0.005;
  for (const [z, y] of SIDE_WINDOWS) {
    const pane = windowFrame(WINDOW.width, WINDOW.height);
    pane.rotation.y = Math.PI / 2;
    pane.position.set(side, y, z);
    office.add(pane);
  }

  const roofUnit = outlined(
    new BoxGeometry(0.7, 0.3, 0.5),
    new MeshBasicMaterial({ color: INK }),
    office,
  );
  roofUnit.position.set(0.55, BUILDING.height + 0.15, -0.35);
  return office;
}

function buildGround() {
  const ground = new Group();
  const floor = outlined(
    new BoxGeometry(8, 0.08, 5.2),
    new MeshBasicMaterial({ color: GROUND }),
    ground,
  );
  floor.position.y = -0.04;
  for (const z of [-RAIL_Z, RAIL_Z]) {
    const geometry = new BufferGeometry();
    geometry.setAttribute(
      "position",
      new Float32BufferAttribute([TRACK.from - 0.6, 0.01, z, TRACK.to + 0.6, 0.01, z], 3),
    );
    const rail = new Line(
      geometry,
      new LineDashedMaterial({ color: INK, dashSize: 0.18, gapSize: 0.14 }),
    );
    rail.computeLineDistances();
    ground.add(rail);
  }
  return ground;
}

function buildGantry() {
  const gantry = new Group();
  const steel = new MeshBasicMaterial({ color: INK });
  for (const z of [-RAIL_Z, RAIL_Z]) {
    const post = new Mesh(new BoxGeometry(0.16, 3.7, 0.16), steel);
    post.position.set(0, 1.85, z);
    gantry.add(post);
  }
  const beam = new Mesh(new BoxGeometry(0.22, 0.22, 4.1), steel);
  beam.position.set(0, 3.7, 0);
  gantry.add(beam);

  const plane = new Mesh(
    new PlaneGeometry(3.8, 3.6),
    new MeshBasicMaterial({
      color: CARBON,
      transparent: true,
      opacity: 0.42,
      side: DoubleSide,
      depthWrite: false,
    }),
  );
  plane.rotation.y = Math.PI / 2;
  plane.position.set(0, 1.8, 0);
  gantry.add(plane);

  const lineGeometry = new BufferGeometry();
  lineGeometry.setAttribute(
    "position",
    new Float32BufferAttribute([0, 0.02, -1.9, 0, 0.02, 1.9], 3),
  );
  gantry.add(new Line(lineGeometry, new LineBasicMaterial({ color: DEFECT })));
  return gantry;
}

function frameKey(frame: InspectionFrame) {
  return `${frame.station}|${frame.revealed.join(",")}|${frame.stamped}|${frame.finished}`;
}

/** Mounts the inspection line into `container`, plays its timeline once and keeps rendering until disposed. */
export function createOfficeScene(
  container: HTMLElement,
  options: OfficeSceneOptions,
): OfficeScene {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.domElement.setAttribute("aria-hidden", "true");
  renderer.domElement.style.display = "block";
  container.appendChild(renderer.domElement);
  let failed = false;
  renderer.debug.onShaderError = () => {
    if (failed) return;
    failed = true;
    options.onError();
  };

  const scene = new Scene();
  const world = new Group();
  scene.add(world);
  const office = buildOffice();
  const gantry = buildGantry();
  world.add(buildGround(), office, gantry);

  const camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 100);
  camera.position.set(7, 6, 7);
  camera.lookAt(0, 1.3, 0);

  const resize = () => {
    const { clientWidth: width, clientHeight: height } = container;
    if (width === 0 || height === 0) return;
    renderer.setSize(width, height, false);
    renderer.domElement.style.width = `${width}px`;
    renderer.domElement.style.height = `${height}px`;
    const aspect = width / height;
    const half = aspect > 1.1 ? 3.6 : 4.4;
    camera.left = -half * aspect;
    camera.right = half * aspect;
    camera.top = half;
    camera.bottom = -half;
    camera.updateProjectionMatrix();
  };
  resize();
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(container);

  let tilt = 0;
  let targetTilt = 0;
  const onPointer = (event: PointerEvent) => {
    const rect = container.getBoundingClientRect();
    targetTilt = ((event.clientX - rect.left) / rect.width - 0.5) * 0.18;
  };
  container.addEventListener("pointermove", onPointer);

  const projected = new Vector3();
  const placePins = (frame: InspectionFrame) => {
    const { clientWidth: width, clientHeight: height } = container;
    for (const [id, pin] of options.pins) {
      const anchor = ANCHORS[id];
      if (!anchor) continue;
      projected.copy(anchor).applyMatrix4(world.matrixWorld).project(camera);
      pin.style.transform = `translate(${((projected.x + 1) / 2) * width}px, ${((1 - projected.y) / 2) * height}px)`;
      pin.dataset.revealed = String(frame.revealed.includes(id));
    }
  };

  let visible = true;
  const intersection = new IntersectionObserver(([entry]) => {
    visible = entry?.isIntersecting ?? true;
  });
  intersection.observe(container);

  let lastKey = "";
  let elapsed = 0;
  let previous = performance.now();
  let raf = 0;
  const tick = (now: number) => {
    raf = requestAnimationFrame(tick);
    const delta = now - previous;
    previous = now;
    if (!visible || document.hidden) return;
    elapsed += Math.min(delta, 100);
    const frame = inspectionFrameAt(elapsed);

    office.scale.y = Math.max(frame.build, 0.001);
    gantry.position.x = TRACK.from + (TRACK.to - TRACK.from) * frame.sweep;
    gantry.visible = frame.station !== "inventory";
    tilt += (targetTilt - tilt) * 0.06;
    world.rotation.y = tilt;
    world.updateMatrixWorld();

    renderer.render(scene, camera);
    placePins(frame);
    const key = frameKey(frame);
    if (key !== lastKey) {
      lastKey = key;
      options.onFrame(frame);
    }
  };
  raf = requestAnimationFrame(tick);

  return {
    finish: () => {
      elapsed = RUN_MS;
    },
    replay: () => {
      elapsed = 0;
    },
    dispose: () => {
      cancelAnimationFrame(raf);
      resizeObserver.disconnect();
      intersection.disconnect();
      container.removeEventListener("pointermove", onPointer);
      scene.traverse((object) => {
        if (object instanceof Mesh || object instanceof Line || object instanceof LineSegments) {
          object.geometry.dispose();
          const materials: Material[] = Array.isArray(object.material)
            ? object.material
            : [object.material];
          for (const material of materials) material.dispose();
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}
