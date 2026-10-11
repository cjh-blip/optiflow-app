/* STF 生成（纯文本格式，源自 BHoM 逆向；我们这条链已用它真机导入验证过）。
   注意两条经验：
   - 房间轮廓按 IR 的 polygon（米）原样写出，Height 用我给的净高（**不是** config 里那个错的 2.8）。
   - 灯位名带实例序号（如 `CIRCLE-r7.6-0`）——DIALux 会按名字建原型，**同名才会共用原型**；
     v0.1 沿用已验证的带序号写法（阵列路线不受影响）。 */

const CIRCLE_R_CM = 7.6;              // 点灯：圆，半径 7.6 cm（取自 ParseConfig 的半径区间）
const RECT_W_MM = 1555.0, RECT_H_MM = 300.0;   // 线形灯：矩形 1555×300 mm

const f3 = (v) => (Math.round(Number(v) * 1000) / 1000).toString();

export function buildStf({ roomName, polygon, ceilH, luminaires, projectName, dateStr }) {
  const pts = polygon ?? [];
  const L = [];
  L.push("[VERSION]");
  L.push("STFF=1.0");
  L.push("Progname=optiflow-plan-import");
  L.push("Progvers=0.1");
  L.push("");
  L.push("[PROJECT]");
  L.push(`Name=${projectName || "optiflow_plan"}`);
  L.push(`Date=${dateStr || new Date().toISOString().slice(0, 10)}`);
  L.push("Planer=optiflow-plan-import");
  L.push("Description=");
  L.push("NrRooms=1");
  L.push("Room1=ROOM.R1");
  L.push("");
  L.push("[ROOM.R1]");
  L.push(`Name=${roomName || "ROOM"}`);
  L.push(`Description=${roomName || "ROOM"}`);
  L.push(`Height=${f3(ceilH ?? 4)}`);
  L.push(`NrPoints=${pts.length}`);
  pts.forEach((p, i) => L.push(`Point${i + 1}=${f3(p[0])} ${f3(p[1])} 0`));

  const lamps = luminaires ?? [];
  lamps.forEach((r, i) => {
    const isLinear = r.kind === "linear";
    const shape = isLinear ? `RECT-${RECT_W_MM.toFixed(1)}x${RECT_H_MM.toFixed(1)}-${i}` : `CIRCLE-r${CIRCLE_R_CM}-${i}`;
    L.push(`Lum${i + 1}=${shape}`);
    L.push(`Lum${i + 1}.Pos=${f3(r.x)} ${f3(r.y)} ${f3(r.z ?? ceilH ?? 4)}`);
    L.push(`Lum${i + 1}.Rot=0 0 0`);
  });

  L.push("NrStruct=0");
  L.push(`NrLums=${lamps.length}`);
  L.push("NrFurns=0");
  return L.join("\n") + "\n";
}

/** 只带房间、不带灯的变体：我们已验证的「起手用」写法（灯由阵列现建）。 */
export function buildStfRoomOnly(opts) {
  return buildStf({ ...opts, luminaires: [] });
}
