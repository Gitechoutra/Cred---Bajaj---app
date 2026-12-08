import { useState } from "react";
import { ArrowRight, CheckCircle2, Info } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { CardLinker } from "../../components/CardLinker";
import { LinkedCardTile } from "../../components/LinkedCardTile";
import { Banner, Button, Card } from "../../components/ui";
import { StepHeader } from "./OnboardingPage";

/** Step 02 — link a credit card with an OTP. Optional: cards are only needed to pay bills by card, and
 *  linking needs SMS, so the step can be skipped and done later from Cards. */
export function CardStep({ onboarding, go }) {
  const { api, user, refreshUser } = useAuth();
  const [linked, setLinked] = useState(null);
  const [skipping, setSkipping] = useState(false);
  const [error, setError] = useState("");
  const smsOff = onboarding.sms_available === false;

  const skip = async () => {
    setSkipping(true); setError("");
    const r = await api("/onboarding/card/skip", { method: "POST" });
    if (!r.ok) { setSkipping(false); setError(r.message); return; }
    await refreshUser();
    go(r.data.next_step);
  };

  const onLinked = async (card) => {
    setLinked(card);
    await refreshUser();
  };

  return (
    <>
      <StepHeader eyebrow="Step 02 · Card" title="Link your credit card"
        text="Select the bank or card provider where you have a credit card. We'll verify it with an OTP to your mobile. You can also do this later." />
      <Card className="p-5 sm:p-7">
        {linked ? (
          <div className="space-y-5">
            <Banner tone="success" icon={CheckCircle2} title="Card linked">
              Your {linked.provider.short_name} card {linked.masked_number} is now linked.
            </Banner>
            <LinkedCardTile card={linked} holder={user.full_name} />
            <Button size="lg" onClick={() => go("security")}>Continue to security <ArrowRight className="w-4 h-4" aria-hidden /></Button>
          </div>
        ) : onboarding.steps.card === "DONE" ? (
          <div className="space-y-4">
            <Banner tone="success" icon={CheckCircle2} title="Your card is linked" />
            <Button onClick={() => go(onboarding.next_step)}>Continue <ArrowRight className="w-4 h-4" aria-hidden /></Button>
          </div>
        ) : smsOff ? (
          <div className="space-y-4">
            <Banner tone="info" icon={Info} title="Card linking isn't available yet">
              Linking a card needs an SMS one-time password, which isn't switched on for Kredo yet. Continue
              without a card — you can link one later from Cards.
            </Banner>
            {error && <Banner tone="error">{error}</Banner>}
            <Button size="lg" onClick={skip} loading={skipping}>Continue without a card <ArrowRight className="w-4 h-4" aria-hidden /></Button>
          </div>
        ) : (
          <>
            <CardLinker onLinked={onLinked} />
            {error && <div className="mt-4"><Banner tone="error">{error}</Banner></div>}
          </>
        )}
      </Card>
      {!linked && onboarding.steps.card !== "DONE" && !smsOff && (
        <div className="mt-4 text-center">
          <Button variant="ghost" size="sm" onClick={skip} loading={skipping}>Skip for now — I'll link a card later</Button>
        </div>
      )}
    </>
  );
}
