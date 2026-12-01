from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    must_change_password: bool = False


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=1, max_length=128)   # strength checked by the password policy
    full_name: str = Field(default="", max_length=100)
    role: str = Field(default="voter", pattern=r"^(voter|admin)$")
    must_change_password: bool = True   # user replaces the password chosen by the admin


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class CandidateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class VoteIn(BaseModel):
    candidate_id: int = Field(ge=0)


class VoteReceipt(BaseModel):
    receipt_id: str
    ballot_hash: str
    signature: str
    signer: str
    tx_hash: str
    block_number: int
    record_index: int
