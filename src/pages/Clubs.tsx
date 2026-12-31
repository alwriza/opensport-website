import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { useDesignCopy } from "@/hooks/useDesignCopy";
import { submitClubRequest, type ClubRequestChannel } from "@/hooks/useClubRequests";

const REPORT_PARTS = [
  { title: "Takeaways for the coach", text: "The five to ten most important findings in plain language, and what to train next." },
  { title: "Possession and match flow", text: "Possession, territory and block height for every five minutes of the match." },
  { title: "Heatmaps", text: "Where each team played and where the ball spent the match." },
  { title: "Losses and recoveries", text: "Every turnover on a pitch map. The dangerous ones, after which the opponent reached the box or shot, are marked separately." },
  { title: "Pressing and transitions", text: "Who wins the ball back in the first five seconds after a loss, and how many players are behind the ball." },
  { title: "Events and key moments", text: "Passes, shots, crosses and headers found by the model, plus goals and big chances as frames and clips with a mini-map." },
];

const STEPS = [
  { marker: "01", title: "Leave a request", text: "Your club, your phone number and where it is easier to write to you." },
  { marker: "02", title: "We write to you", text: "In WhatsApp or Telegram: we agree on the match, the video and the terms." },
  { marker: "03", title: "You get the report", text: "A web page with charts and clips that opens on a phone and can be shown to the team." },
];

const PHONE_DIGITS = /^\d{10,15}$/;

function RequestForm() {
  const copy = useDesignCopy();
  const { i18n } = useTranslation();
  const [club, setClub] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [channel, setChannel] = useState<ClubRequestChannel>("whatsapp");
  const [video, setVideo] = useState("");
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [phoneTouched, setPhoneTouched] = useState(false);
  const phoneValid = PHONE_DIGITS.test(phone.replace(/\D/g, ""));
  const phoneInvalid = phoneTouched && !phoneValid;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!phoneValid) { setPhoneTouched(true); return; }
    setState("sending");
    try {
      await submitClubRequest({
        club: club.trim(),
        contact_name: name.trim(),
        phone: phone.trim(),
        channel,
        video_url: video.trim() || null,
        comment: comment.trim() || null,
        language: (i18n.resolvedLanguage || i18n.language).split("-")[0],
      });
    } catch (error) {
      console.error("club request failed", error);
      setState("error");
      return;
    }
    setState("sent");
  };

  if (state === "sent") {
    return <div className="club-form club-form-sent" role="status">
      <span className="design-eyebrow">{copy("Request sent")}</span>
      <h3>{copy("Thank you. We will write to you soon.")}</h3>
      <p>{channel === "whatsapp" ? copy("We will write to you in WhatsApp at") : copy("We will write to you in Telegram at")} <span className="design-mono">{phone.trim()}</span></p>
    </div>;
  }

  return <form className="club-form" onSubmit={submit}>
    <label className="club-field">
      <span>{copy("Club or team")}</span>
      <input required maxLength={120} value={club} onChange={e => setClub(e.target.value)} autoComplete="organization" />
    </label>
    <label className="club-field">
      <span>{copy("Your name")}</span>
      <input required maxLength={120} value={name} onChange={e => setName(e.target.value)} autoComplete="name" />
    </label>
    <label className="club-field">
      <span>{copy("Phone number")}</span>
      <input required type="tel" inputMode="tel" maxLength={40} placeholder="+7 700 000 00 00" value={phone} onChange={e => setPhone(e.target.value)} onBlur={() => setPhoneTouched(phone.trim() !== "")}
        autoComplete="tel" aria-invalid={phoneInvalid} aria-describedby={phoneInvalid ? "club-phone-error" : undefined} />
      {phoneInvalid && <small id="club-phone-error" className="club-field-error">{copy("Enter the number with the country code, for example +7 700 000 00 00.")}</small>}
    </label>
    <fieldset className="club-field">
      <legend>{copy("Where should we write?")}</legend>
      <div className="club-channels">
        {(["whatsapp", "telegram"] as const).map(value => <label key={value} className="club-channel" data-checked={channel === value}>
          <input type="radio" name="channel" value={value} checked={channel === value} onChange={() => setChannel(value)} />
          {value === "whatsapp" ? "WhatsApp" : "Telegram"}
        </label>)}
      </div>
    </fieldset>
    <label className="club-field">
      <span>{copy("Link to the match video")} <em>{copy("optional")}</em></span>
      <input type="url" maxLength={500} placeholder="https://youtube.com/…" value={video} onChange={e => setVideo(e.target.value)} />
    </label>
    <label className="club-field">
      <span>{copy("What matters most to you?")} <em>{copy("optional")}</em></span>
      <textarea rows={3} maxLength={1000} value={comment} onChange={e => setComment(e.target.value)}
        placeholder={copy("For example: why we concede after our own goals")} />
    </label>
    {state === "error" && <p className="club-field-error" role="alert">{copy("The request did not go through. Please try again in a minute.")}</p>}
    <button className="design-button club-submit" type="submit" disabled={state === "sending"}>
      {state === "sending" && <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />}
      {copy("Send request")}
    </button>
    <p className="club-form-note">{copy("We use your number only to contact you about this analysis.")}</p>
  </form>;
}

export default function Clubs() {
  const copy = useDesignCopy();
  const { i18n } = useTranslation();

  return (
    <main className="design-page landing" lang={i18n.resolvedLanguage}>
      <section className="journey-about-hero">
        <span className="landing-eyebrow">{copy("For clubs and academies · beta")}</span>
        <h1 className="landing-title">
          {copy("clubs-title-1")}<br />
          {copy("clubs-title-2")}<br />
          {copy("clubs-title-3")}</h1>
        <p className="landing-description">
          {copy("Send us a recording of a full match. Computer-vision models follow every player and the ball, and you get a report for the coach: possession, pressing, losses, heatmaps and key moments with clips. No sensors and no special cameras.")}</p>
        <div className="landing-actions">
          <a className="design-button" href="#request">{copy("Leave a request")}</a>
        </div>
        <div className="landing-facts">
          <div className="landing-fact">
            <span className="landing-fact-value">90′</span>
            <span className="landing-fact-caption">{copy("The whole match, not highlights")}</span>
          </div>
          <div className="landing-fact">
            <span className="landing-fact-value">5′</span>
            <span className="landing-fact-caption">{copy("Match flow in five-minute steps")}</span>
          </div>
          <div className="landing-fact">
            <span className="landing-fact-value">8</span>
            <span className="landing-fact-caption">{copy("Types of events the model finds")}</span>
          </div>
          <div className="landing-fact">
            <span className="landing-fact-value">0</span>
            <span className="landing-fact-caption">{copy("Sensors or special cameras")}</span>
          </div>
        </div>
      </section>

      <section className="landing-roadmap" aria-labelledby="clubs-report-title">
        <div className="landing-roadmap-heading">
          <span className="design-eyebrow">{copy("What is in the report")}</span>
          <h2 className="landing-roadmap-title" id="clubs-report-title">{copy("What the coach gets")}</h2>
          <p className="landing-roadmap-intro">{copy("Every chart comes with a takeaway in plain words. Where the data is not enough for a conclusion, the report says which moments to rewatch on video.")}</p>
        </div>
        <ol className="landing-roadmap-items club-parts">
          {REPORT_PARTS.map((part, index) => <li className="landing-roadmap-item" key={part.title}>
            <span className="landing-roadmap-status">{String(index + 1).padStart(2, "0")}</span>
            <div className="landing-roadmap-copy">
              <h3 className="landing-roadmap-item-title">{copy(part.title)}</h3>
              <p className="landing-roadmap-description">{copy(part.text)}</p>
            </div>
          </li>)}
        </ol>
      </section>

      <section className="landing-science club-how" aria-labelledby="clubs-how-title">
        <div className="landing-science-intro">
          <span className="landing-science-eyebrow">{copy("How it works")}</span>
          <h2 className="landing-science-title" id="clubs-how-title">{copy("Three")}<br />{copy("steps")}</h2>
          <p className="landing-science-description">
            {copy("Any recording of the whole match will do: a broadcast, a stream or a wide camera from the stand. The better the picture, the more precise the numbers, but even 360p is enough to start. A YouTube or Google Drive link is the easiest way to send it.")}</p>
        </div>
        <div className="landing-science-metrics">
          {STEPS.map((step, index) => <div className={index === STEPS.length - 1 ? "landing-science-metric-last" : "landing-science-metric"} key={step.marker}>
            <span className="landing-science-angle">{step.marker}</span>
            <div className="landing-science-copy">
              <span className="landing-science-metric-title">{copy(step.title)}</span>
              <span className="landing-science-metric-description">{copy(step.text)}</span>
            </div>
          </div>)}
        </div>
      </section>

      <section className="club-request" id="request" aria-labelledby="clubs-request-title">
        <div className="landing-roadmap-heading">
          <span className="design-eyebrow">{copy("Request")}</span>
          <h2 className="landing-roadmap-title" id="clubs-request-title">{copy("Analyse your match")}</h2>
          <p className="landing-roadmap-intro">{copy("Leave your number and we will write to you ourselves to agree on the match and the terms.")}</p>
          <div className="club-honest">
            <span className="design-eyebrow">{copy("Honestly about accuracy")}</span>
            <p>{copy("This is a beta. Every number comes from models, not from a person watching the match. Passes and shots are the least reliable part, so next to each number we write how far to trust it and flag the moments worth checking on video.")}</p>
          </div>
        </div>
        <RequestForm />
      </section>
    </main>
  );
}
