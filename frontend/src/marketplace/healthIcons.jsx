// Loan Health's own outline icons (24px grid, drawn with the current text colour), in the same style as the phone
// menu's icons (MarketplaceMobileMenu.jsx).
const PATHS = {
  bureau: "M3 20h18M4.5 20V9.5L12 4l7.5 5.5V20M8.5 20v-6.5M12 20v-6.5M15.5 20v-6.5",
  check: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM8 12.2l2.8 2.8L16 9.5",
  percent: "M18.5 5.5l-13 13M7.5 9.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM16.5 18.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  alert: "M12 3.5 2.5 20h19L12 3.5ZM12 10v4.5M12 17.5h.01",
  edit: "M4 20h4L19.5 8.5l-4-4L4 16v4ZM13.5 6.5l4 4",
  phone: "M5 3.5h3.5l2 5-2.5 1.6a11 11 0 0 0 5.9 5.9l1.6-2.5 5 2V19a1.5 1.5 0 0 1-1.6 1.5A16.5 16.5 0 0 1 3.5 5.1 1.5 1.5 0 0 1 5 3.5Z",
  user: "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 21a7.5 7.5 0 0 1 15 0",
  briefcase: "M3.5 8h17v11.5h-17zM9 8V5.5h6V8M3.5 13.5h17",
  loop: "M4.5 12a7.5 7.5 0 0 1 13.2-4.9M19.5 4v4h-4M19.5 12a7.5 7.5 0 0 1-13.2 4.9M4.5 20v-4h4",
  team: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20.5a6.5 6.5 0 0 1 13 0M15.5 4.3a3.5 3.5 0 0 1 0 6.4M17.5 14a6.5 6.5 0 0 1 4 6.5",
  start: "M8.5 3.5h7v3h-7zM6.5 5h-2v16h15V5h-2M8 12h8M8 16h5",
  doc: "M6 3h8.5L19 7.5V21H6zM14 3v5h5M9 13h7M9 17h7",
  tool: "M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM16.75 13.5V20M13.5 16.75H20",
  lock: "M5.5 11h13v10h-13zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11M12 15v2.5",
  scale: "M12 4v16M7.5 20h9M4.5 7.5h15M12 4.5 10.5 7.5M6.5 7.5 3.5 14a3 3 0 0 0 6 0l-3-6.5M17.5 7.5l-3 6.5a3 3 0 0 0 6 0l-3-6.5",
  shield: "M12 3 4.5 6v6c0 4.6 3.2 7.8 7.5 9 4.3-1.2 7.5-4.4 7.5-9V6L12 3ZM9 12l2.2 2.2L15.5 10",
  search: "M10.5 17.5a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20.5 20.5l-5-5",
  chat: "M4 4.5h16v11.5H9.5L4 20.5v-16ZM8.5 9h7M8.5 12h4.5",
  flag: "M5 21V4M5 4h11.5l-2 4 2 4H5",
  pulse: "M3 12h4l2.5-6.5 4 13 2.5-6.5H21",
};

export default function HIcon({ name, size = 22, className = "lhh-ico" }) {
  return <svg className={className} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name] || PATHS.check} /></svg>;
}
