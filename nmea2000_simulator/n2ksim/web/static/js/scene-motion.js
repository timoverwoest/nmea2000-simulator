// How the boat of the 3D view moves and trims its sails between two messages.
import { RADIANS, clamp, towards, turn } from "./scene-math.js";
import { trim } from "./scene-sails.js";

const KNOT = 1852 / 3600;

// What the boat does in the picture. The page gets a new status twice per second; in
// between, every value moves on smoothly.
export const createMotion = () => {
  let wanted = null;
  let now = null;

  const update = ({ boat }) => {
    wanted = {
      heading: boat.heading * RADIANS,
      heel: boat.heel * RADIANS,
      rudder: boat.rudder * RADIANS,
      leeway: boat.leeway * RADIANS,
      speed: boat.speed_water * KNOT,
      wind: boat.wind_speed_apparent,
      angle: boat.wind_angle_apparent * RADIANS,
      activity: boat.activity,
    };
    if (now) return;
    const sails = trim(wanted.angle, wanted.wind);
    now = {
      ...wanted,
      ...sails,
      hoist: wanted.activity === "sailing" ? 1 : 0,
      rate: 0,
      heave: 0,
      pitch: 0,
      roll: 0,
      sinking: 0,
      settling: 0,
    };
  };

  const step = (seconds, sea, plan) => {
    const before = now.heading;
    now.heading += turn(now.heading, wanted.heading) * (1 - Math.exp(-seconds));
    if (seconds > 0) {
      const rate = (now.heading - before) / seconds;
      now.rate = towards(now.rate, rate, seconds, 1);
    }
    now.angle += turn(now.angle, wanted.angle) * (1 - Math.exp(-seconds / 0.6));
    for (const key of ["heel", "rudder", "leeway", "speed", "wind"]) {
      now[key] = towards(now[key], wanted[key], seconds, 0.6);
    }
    now.activity = wanted.activity;
    const sails = trim(now.angle, now.wind);
    // Without a sail, the boom is tied up in the middle.
    if (now.activity !== "sailing") sails.main = 0;
    for (const key of ["side", "main", "jib", "flap"]) {
      now[key] = towards(now[key], sails[key], seconds, 0.7);
    }
    now.reef = towards(now.reef, sails.reef, seconds, 4);
    const hoist = now.activity === "sailing" ? 1 : 0;
    now.hoist = clamp(
      now.hoist + Math.sign(hoist - now.hoist) * seconds * 0.25,
      0,
      1
    );
    if (Math.abs(hoist - now.hoist) < 0.01) now.hoist = hoist;

    // The boat lies on the same waves as in the picture. It is heavy, so it follows them
    // a little later, and short waves hardly move it.
    const [s, c] = [Math.sin(now.heading), Math.cos(now.heading)];
    const level = (ahead, aside) =>
      sea.height(s * ahead + c * aside, -c * ahead + s * aside);
    const [far, wide] = [plan.waterline * 0.38, plan.beam * 0.4];
    const [bow, stern] = [level(far, 0), level(-far, 0)];
    const [port, starboard] = [level(0, -wide), level(0, wide)];
    const heave = (bow + stern + port + starboard) / 4;
    const { heave: high } = now;
    now.heave = towards(now.heave, heave, seconds, 0.22);
    const pitch = Math.atan2(bow - stern, 2 * far) * 0.8;
    const old = now.pitch;
    now.pitch = towards(now.pitch, pitch, seconds, 0.3);
    const roll = Math.atan2(port - starboard, 2 * wide) * 0.45;
    now.roll = towards(now.roll, roll, seconds, 0.6);
    if (seconds > 0) {
      // How fast the bow and the stern come down.
      const [fall, tip] = [high - now.heave, (old - now.pitch) * far];
      now.sinking = towards(now.sinking, (fall + tip) / seconds, seconds, 0.1);
      now.settling = towards(
        now.settling,
        (fall - tip) / seconds,
        seconds,
        0.1
      );
    }
  };

  return {
    update,
    step,
    get now() {
      return now;
    },
  };
};
