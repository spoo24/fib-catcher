// The "Tell a friend" menu. App logos are from Simple Icons (simpleicons.org).

const GAME_LINK = "https://fib-catcher.onrender.com/";
// No emoji: some apps show them as question marks.
const MESSAGE = `I just played Fib Catcher and really enjoyed it!

Professor Fib teaches you a quick lesson, but he sneaks in lies. You have to interrupt him out loud and catch them.

Think he can't fool you? Give it a try:
${GAME_LINK}`;
const SUBJECT = "Can you catch the lie?";
const ON_PHONE = matchMedia("(pointer: coarse)").matches;

const enc = encodeURIComponent;
const SHARE_APPS = [
  { name: "WhatsApp", colour: "#1fa855", href: `https://api.whatsapp.com/send?text=${enc(MESSAGE)}`,
    icon: "M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413Z" },
  { name: "X", colour: "#000", href: `https://x.com/intent/post?text=${enc(MESSAGE)}`,
    icon: "M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z" },
  // One email button: Gmail in the browser on a computer, and the mail app on a phone.
  { name: "Gmail", colour: "#d93025", hidden: ON_PHONE,
    href: `https://mail.google.com/mail/?view=cm&fs=1&su=${enc(SUBJECT)}&body=${enc(MESSAGE)}`,
    icon: "M24 5.457v13.909c0 .904-.732 1.636-1.636 1.636h-3.819V11.73L12 16.64l-6.545-4.91v9.273H1.636A1.636 1.636 0 0 1 0 19.366V5.457c0-2.023 2.309-3.178 3.927-1.964L5.455 4.64 12 9.548l6.545-4.91 1.528-1.145C21.69 2.28 24 3.434 24 5.457z" },
  { name: "Email", colour: "#5b5470", hidden: !ON_PHONE, href: `mailto:?subject=${enc(SUBJECT)}&body=${enc(MESSAGE)}`,
    icon: "M2 4h20a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zm10 9.2L22 7V6H2v1z" },
];
const COPY_ICON = "M8 1h12a2 2 0 0 1 2 2v14h-2V3H8zM4 5h11a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z";
const LINK_ICON = "M3.9 12A3.1 3.1 0 0 1 7 8.9h4V7H7a5 5 0 0 0 0 10h4v-1.9H7A3.1 3.1 0 0 1 3.9 12zM8 13h8v-2H8zm9-6h-4v1.9h4a3.1 3.1 0 0 1 0 6.2h-4V17h4a5 5 0 0 0 0-10z";
const MORE_ICON = "M5 9.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zm7 0a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zm7 0a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5z";

// A link or button with a logo. say() changes its words for a moment.
function shareItem(tag, name, path, colour = "#22183a") {
  const item = document.createElement(tag);
  const label = document.createElement("span");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.style.fill = colour;
  shape.setAttribute("d", path);
  svg.append(shape);
  label.textContent = name;
  item.append(svg, label);
  let timer;
  const say = (text) => {
    clearTimeout(timer);
    label.textContent = text;
    timer = setTimeout(() => { label.textContent = name; }, 2500);
  };
  return { item, say };
}

function fillShareMenu(menu) {
  for (const app of SHARE_APPS.filter((a) => !a.hidden)) {
    const { item, say } = shareItem("a", app.name, app.icon, app.colour);
    item.href = app.href;
    if (!app.href.startsWith("mailto:")) Object.assign(item, { target: "_blank", rel: "noopener" });
    item.onclick = () => say("Opening...");  // the other app can take a few seconds
    menu.append(item);
  }
  for (const [name, text, icon] of [["Copy message", MESSAGE, COPY_ICON], ["Copy link", GAME_LINK, LINK_ICON]]) {
    const { item, say } = shareItem("button", name, icon);
    item.onclick = async () => {
      try {
        await navigator.clipboard.writeText(text);
        say("Copied!");
      } catch {
        prompt("Copy this:", text.replace(/\n+/g, " "));
      }
    };
    menu.append(item);
  }
  // The phone's own list of apps, such as Instagram and Messages. On a computer it offers very little.
  if (navigator.share && ON_PHONE) {
    const { item } = shareItem("button", "More apps", MORE_ICON);
    item.onclick = () => navigator.share({ text: MESSAGE }).catch(() => {});
    menu.append(item);
  }
}
