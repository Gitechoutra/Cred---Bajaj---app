import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { MotionConfig, motion } from "motion/react";
import { ArrowRight } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { Card, Skeleton } from "../../components/ui";
import { useApp } from "./AppContext";
import { CardsTile, TransferTile, list } from "./HomeWidgets";
import { BillsHomeSection } from "./BillsHome";
import { ActivityRow } from "./ActivityList";
import { HomeMoney } from "./HomeMoney";

const greeting = () => {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
};

/** Home: Money transfer (Cards · Transfer to self), Bills & Payments, totals with what is due, and recent activity. */
export function HomePage() {
  const { api, user } = useAuth();
  const { version } = useApp();
  const [cards, setCards] = useState(null);
  const [recent, setRecent] = useState(null);

  const load = useCallback(async () => {
    const [c, p] = await Promise.all([api("/cards"), api("/activity?per_page=4")]);
    setCards(c.ok ? c.data.cards : []);
    setRecent(p.ok ? p.data.items : []);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  const first = (user.full_name || "").split(" ")[0];

  return (
    <MotionConfig reducedMotion="user">
      <div className="flex flex-wrap items-end justify-between gap-3 mb-6">
        <div>
          <p className="text-sm text-muted">{greeting()},</p>
          <h1 className="text-2xl sm:text-[28px] font-extrabold tracking-tight text-fg">{first || "Welcome back"}</h1>
        </div>
        <p className="text-sm text-muted">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</p>
      </div>

      {/* Money transfer */}
      <section aria-labelledby="mt-h" className="mb-10">
        <h2 id="mt-h" className="text-lg font-bold text-fg mb-4">Money transfer</h2>
        <motion.div variants={list} initial="hidden" animate="show" className="grid grid-cols-1 xs:grid-cols-2 gap-3 sm:gap-4">
          <CardsTile cards={cards} />
          <TransferTile />
        </motion.div>
      </section>

      {/* Bills & Payments */}
      <BillsHomeSection />

      <HomeMoney version={version} />

      <Card className="p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3 mb-3">
          <h2 className="text-lg font-bold text-fg">Recent activity</h2>
          <Link to="/dashboard/history" className="text-sm font-semibold text-accent hover:underline underline-offset-4 inline-flex items-center gap-1">
            History <ArrowRight className="w-3.5 h-3.5" aria-hidden />
          </Link>
        </div>
        {recent === null ? <Skeleton className="h-16" /> : recent.length === 0 ? (
          <p className="text-sm text-muted">No payments yet.</p>
        ) : (
          <ul className="divide-y divide-line">
            {recent.map((i) => <ActivityRow key={i.id} item={i} />)}
          </ul>
        )}
      </Card>
    </MotionConfig>
  );
}
