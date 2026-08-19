import React, { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { X } from "lucide-react";
import { getRoles } from "@/services/roles";
import { useTranslation } from "react-i18next";
import { useArea } from "@/contexts/AreaContext";

const GROUP_OPTIONS = [
  { value: 2, label: "MS" },
  { value: 4, label: "PA" },
];

export default function UpdateUserModal({ isOpen, onClose, onSubmit, loading, userData }) {
  const { t } = useTranslation();
  const { areaData, loading: areaLoading } = useArea();
  const [formData, setFormData] = useState({
    username: "",
    password: "",
    roles: [],
    area_id: 0,
    group_id: 0,
  });

  const [errors, setErrors] = useState({});
  const [roles, setRoles] = useState([]);
  const [rolesLoading, setRolesLoading] = useState(false);

  useEffect(() => {
    if (isOpen && userData) {
      setFormData({
        username: userData.username || "",
        password: "",
        roles: [],
        area_id: Number(userData.area_id) || 0,
        group_id: Number(userData.group_id) || 0,
      });
    }
  }, [isOpen, userData]);

  // Load roles khi modal mở, sau đó fill role hiện tại của user
  useEffect(() => {
    const loadRoles = async () => {
      if (isOpen) {
        try {
          setRolesLoading(true);
          const rolesData = await getRoles();
          setRoles(rolesData || []);

          if (userData && Array.isArray(userData.roles) && userData.roles.length > 0) {
            const currentRoleName = userData.roles[0];
            const matchedRole = (rolesData || []).find((r) => r.name === currentRoleName);
            if (matchedRole) {
              setFormData((prev) => ({ ...prev, roles: [matchedRole.id] }));
            }
          }
        } catch (error) {
          console.error("Error loading roles:", error);
          setErrors((prev) => ({
            ...prev,
            roles: t("users.roleLoadingError"),
          }));
        } finally {
          setRolesLoading(false);
        }
      }
    };

    loadRoles();
  }, [isOpen, userData]);

  const validateForm = () => {
    const newErrors = {};
    if (!formData.username.trim()) {
      newErrors.username = t("users.usernameRequired");
    } else if (formData.username.length < 1) {
      newErrors.username = t("users.usernameMinLength");
    }
    if (!formData.area_id || formData.area_id === 0) {
      newErrors.area_id = t("users.areaRequired") || "Vui lòng chọn khu vực";
    }
    if (!formData.group_id || formData.group_id === 0) {
      newErrors.group_id = t("users.groupRequired") || "Vui lòng chọn nhóm";
    }
    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (validateForm()) {
      const payload = {
        username: formData.username,
        roles: formData.roles,
        area_id: Number(formData.area_id),
        group_id: Number(formData.group_id),
      };
      if (formData.password.trim()) {
        payload.password = formData.password;
      }
      onSubmit(payload);
    }
  };

  const handleInputChange = (field, value) => {
    setFormData((prev) => ({
      ...prev,
      [field]: value,
    }));

    if (errors[field]) {
      setErrors((prev) => ({
        ...prev,
        [field]: "",
      }));
    }
  };

  const handleClose = () => {
    setFormData({
      username: "",
      password: "",
      roles: [],
      area_id: 0,
      group_id: 0,
    });
    setErrors({});
    onClose();
  };

  if (!isOpen) return null;

  const groupSelectValue =
    formData.group_id === 2 || formData.group_id === 4
      ? String(formData.group_id)
      : formData.group_id
        ? String(formData.group_id)
        : "";

  return (
    <div className="fixed inset-0 bg-opacity-50 backdrop-blur-sm flex items-center justify-center z-50">
      <Card className="w-full max-w-md mx-4 bg-gray-400" style={{ borderRadius: "30px" }}>
        <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-4">
          <div>
            <CardTitle>{t("users.updateUser")}</CardTitle>
            <CardDescription>{t("users.updateUserDescription")}</CardDescription>
          </div>
          <Button variant="ghost" size="sm" onClick={handleClose}>
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>

        <form onSubmit={handleSubmit}>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="username">{t("users.username")}</Label>
              <Input
                id="username"
                type="text"
                placeholder={t("users.usernamePlaceholder")}
                style={{ backgroundColor: "#fff" }}
                value={formData.username}
                onChange={(e) => handleInputChange("username", e.target.value)}
                className={errors.username ? "border-red-500" : ""}
              />
              {errors.username && <p className="text-sm text-red-500">{errors.username}</p>}
            </div>

            <div className="space-y-2">
              <Label htmlFor="password">{t("users.password")}</Label>
              <Input
                id="password"
                type="password"
                placeholder={t("users.passwordPlaceholder")}
                style={{ backgroundColor: "#fff" }}
                value={formData.password}
                onChange={(e) => handleInputChange("password", e.target.value)}
                className={errors.password ? "border-red-500" : ""}
              />
              {errors.password && <p className="text-sm text-red-500">{errors.password}</p>}
            </div>

            <div className="space-y-2">
              <Label htmlFor="roles">{t("users.role")}</Label>
              <Select
                value={formData.roles[0] || ""}
                onValueChange={(value) => handleInputChange("roles", [value])}
                disabled={rolesLoading}
              >
                <SelectTrigger style={{ backgroundColor: "#fff" }}>
                  <SelectValue placeholder={rolesLoading ? t("users.loadingRoles") : t("users.selectRole")} />
                </SelectTrigger>
                <SelectContent>
                  {roles.map((role) => (
                    <SelectItem key={role.id} value={role.id}>
                      {role.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {errors.roles && <p className="text-sm text-red-500">{errors.roles}</p>}
            </div>

            <div className="space-y-2">
              <Label htmlFor="area_id">{t("users.area") || "Khu vực"}</Label>
              <Select
                value={formData.area_id ? String(formData.area_id) : ""}
                onValueChange={(value) => handleInputChange("area_id", parseInt(value, 10))}
                disabled={areaLoading || areaData.length === 0}
              >
                <SelectTrigger style={{ backgroundColor: "#fff" }}>
                  <SelectValue
                    placeholder={
                      areaLoading
                        ? t("users.loadingAreas") || "Đang tải khu vực..."
                        : areaData.length === 0
                          ? t("users.noAreas") || "Không có khu vực"
                          : t("users.selectArea") || "Chọn khu vực"
                    }
                  />
                </SelectTrigger>
                <SelectContent>
                  {areaData.map((area) => (
                    <SelectItem key={area.area_id} value={area.area_id.toString()}>
                      {area.area_name} (ID: {area.area_id})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {errors.area_id && <p className="text-sm text-red-500">{errors.area_id}</p>}
            </div>

            <div className="space-y-2">
              <Label htmlFor="group_id">{t("users.group") || "Nhóm"}</Label>
              <Select
                value={groupSelectValue}
                onValueChange={(value) => handleInputChange("group_id", parseInt(value, 10))}
              >
                <SelectTrigger style={{ backgroundColor: "#fff" }}>
                  <SelectValue placeholder={t("users.selectGroup") || "Chọn nhóm"} />
                </SelectTrigger>
                <SelectContent>
                  {GROUP_OPTIONS.map((g) => (
                    <SelectItem key={g.value} value={String(g.value)}>
                      {g.label} (ID: {g.value})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                id="group_id_custom"
                type="number"
                min={0}
                placeholder={t("users.groupIdPlaceholder") || "Hoặc nhập group_id khác"}
                style={{ backgroundColor: "#fff" }}
                value={formData.group_id === 0 ? "" : String(formData.group_id)}
                onChange={(e) =>
                  handleInputChange("group_id", e.target.value === "" ? 0 : parseInt(e.target.value, 10) || 0)
                }
                className={errors.group_id ? "border-red-500" : ""}
              />
              {errors.group_id && <p className="text-sm text-red-500">{errors.group_id}</p>}
            </div>
          </CardContent>

          <CardFooter className="flex justify-end space-x-2">
            <Button type="button" variant="outline" onClick={handleClose}>
              {t("users.cancel")}
            </Button>
            <Button type="submit" disabled={loading}>
              {loading ? t("users.loading") : t("users.updateUser")}
            </Button>
          </CardFooter>
        </form>
      </Card>
    </div>
  );
}
