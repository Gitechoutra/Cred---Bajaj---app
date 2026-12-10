import { createContext, useContext } from "react";

/** Shared by every dashboard section: a version counter that bumps after a payment or a change,
 *  so sections reload their data. */
export const AppCtx = createContext({ version: 0, reload: () => {}, unread: 0, setUnread: () => {} });
export const useApp = () => useContext(AppCtx);
