import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/hooks/use-toast";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { supabase } from "@/integrations/supabase/client";

const CONTACT_EMAIL = "contact@opensport.app";

/** In-app account deletion (App Store 5.1.1(v)) and the public web link Google Play requires. */
export default function DeleteAccount() {
  const { t } = useTranslation("account");
  const { toast } = useToast();
  const navigate = useNavigate();
  const { isLoaded, isSignedIn } = useCurrentUser();
  const [confirmation, setConfirmation] = useState("");
  const [deleting, setDeleting] = useState(false);
  const word = t("delete.confirmWord");
  const what = t("delete.what", { returnObjects: true }) as string[];

  const deleteAccount = async () => {
    setDeleting(true);
    const { error } = await supabase.functions.invoke("delete-account", { method: "POST" });
    if (error) {
      console.error("delete-account failed", error);
      toast({ title: t("delete.failed", { email: CONTACT_EMAIL }), variant: "destructive" });
      setDeleting(false);
      return;
    }
    // The auth user no longer exists on the server: only the local session is left to clear.
    await supabase.auth.signOut({ scope: "local" });
    toast({ title: t("delete.done") });
    navigate("/", { replace: true });
  };

  if (!isLoaded) {
    return <div className="flex min-h-screen items-center justify-center"><Loader2 className="h-8 w-8 animate-spin text-primary" aria-hidden="true" /></div>;
  }

  return (
    <div className="flex min-h-screen items-start justify-center bg-background px-4 py-12">
      <Card className="w-full max-w-lg">
        {isSignedIn ? <>
          <CardHeader>
            <CardTitle>{t("delete.title")}</CardTitle>
            <CardDescription>{t("delete.intro")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            <div className="space-y-2">
              <h2 className="text-sm font-semibold">{t("delete.whatTitle")}</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                {what.map(item => <li key={item}>{item}</li>)}
              </ul>
              <p className="text-sm text-muted-foreground">{t("delete.kept")}</p>
            </div>
            <form className="space-y-3" onSubmit={event => { event.preventDefault(); void deleteAccount(); }}>
              <Label htmlFor="delete-confirmation">{t("delete.confirmLabel", { word })}</Label>
              <Input id="delete-confirmation" value={confirmation} onChange={event => setConfirmation(event.target.value)} autoComplete="off" autoCapitalize="characters" disabled={deleting} />
              <Button type="submit" variant="destructive" className="w-full" disabled={deleting || confirmation.trim().toUpperCase() !== word}>
                {deleting ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />{t("delete.deleting")}</> : t("delete.submit")}
              </Button>
            </form>
          </CardContent>
        </> : <>
          <CardHeader>
            <CardTitle>{t("delete.signedOutTitle")}</CardTitle>
            <CardDescription>{t("delete.signedOutText")}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Button asChild className="w-full"><Link to="/login">{t("delete.signIn")}</Link></Button>
            <p className="text-sm text-muted-foreground">{t("delete.emailOption", { email: CONTACT_EMAIL })}</p>
          </CardContent>
        </>}
      </Card>
    </div>
  );
}
