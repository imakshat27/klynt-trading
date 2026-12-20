/** Join class names, skipping falsy ones: cx("a", cond && "b"). Safe on server and client. */
export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");
